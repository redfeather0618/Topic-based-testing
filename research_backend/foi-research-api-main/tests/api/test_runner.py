"""驗證爬蟲介接使用安全參數，並觀察真實下載迴圈的進度。"""
from pathlib import Path
from unittest.mock import patch
import pytest
from foi_api.models import CrawlRequest
from foi_api.runner import run_crawl
from foi_crawl_lock import CrawlerLock, LockBusy
from foi_ods_crawler import crawl, parse_args, CheckpointStore, download_all_pdfs


def test_adapter_uses_absolute_root_and_fixed_policy(tmp_path, monkeypatch):
    other = tmp_path / "cwd"
    other.mkdir()
    monkeypatch.chdir(other)
    received = []
    def capture(args, *, progress_callback):
        received.append(args)
        return {"validation": {"complete": True}}
    with patch("foi_api.runner.crawl", capture):
        result = run_crawl(CrawlRequest(roc_year=113, start_date="2024-02-29", end_date="2024-03-02"),
                           tmp_path / "data", lambda x: None)
    args = received[0]
    assert args.output_root == (tmp_path / "data").resolve()
    assert args.output.is_absolute() and args.pdf_root.is_absolute()
    assert args.start_month == 2 and args.start_day == 29 and args.end_month == 3
    assert args.overlap_policy == "missing-only" and not args.metadata_only and not args.overwrite
    assert result["validation"]["complete"] is True


def test_crawl_lock_prevents_network_and_releases_after_error(tmp_path):
    args = parse_args(["--output-root", str(tmp_path), "--overlap-policy", "missing-only"])
    with patch("foi_ods_crawler.fetch_soup", side_effect=AssertionError("不應連線")):
        with CrawlerLock(tmp_path):
            with pytest.raises(LockBusy):
                crawl(args)
        with pytest.raises(AssertionError, match="不應連線"):
            crawl(args)
    with CrawlerLock(tmp_path):
        pass


def test_checkpoint_reports_query_batches(tmp_path):
    seen = []
    cp = CheckpointStore(tmp_path / "checkpoint.json", resume=False, on_batch=lambda rows: seen.append(rows))
    cp.put("q", [{"record_id": "1"}], {})
    cp.get("q")
    assert seen == [[{"record_id": "1"}], [{"record_id": "1"}]]


def test_download_loop_reports_failure_counts(tmp_path):
    records = [{"record_id": str(i), "crawl": {}, "local_files": {"planned_pdf_path": str(tmp_path / f"{i}.pdf")}}
               for i in range(2)]
    updates = []
    with patch("foi_ods_crawler.download_pdf", side_effect=[{"status": "downloaded"}, RuntimeError("失敗")]):
        result = download_all_pdfs(client=None, data={"records": records}, metadata_path=tmp_path / "a.json",
                                  overwrite=False, progress_every=0,
                                  progress_callback=lambda **x: updates.append(x))
    assert result["failure_count"] == 1
    assert updates == [{"downloads_processed": 1, "download_failures": 0},
                       {"downloads_processed": 2, "download_failures": 1}]


def test_empty_crawl_reports_all_stages(tmp_path):
    from bs4 import BeautifulSoup
    from foi_ods_crawler import SourceOption
    html = '''<select id="cph_content_ddlTypeID"><option value="100">不受理決定書</option></select>
    <select id="cph_content_ddl_ResultKind"><option value="0">全部</option></select>
    <select id="cph_content_ddlVerticals"><option value="I01">保險業</option></select>'''
    seen = []
    args = parse_args(["--output-root", str(tmp_path), "--document-types", "inadmissible", "--overlap-policy", "missing-only"])
    with patch("foi_ods_crawler.fetch_soup", return_value=BeautifulSoup(html, "html.parser")), \
         patch("foi_ods_crawler.validate_live_form"), patch("foi_ods_crawler.inspect_robots", return_value={"allowed": True}), \
         patch("foi_ods_crawler.extract_site_profile", return_value={}), \
         patch("foi_ods_crawler.get_json_options", side_effect=[[SourceOption("001", "人壽保險")], [SourceOption("1", "類別")]]), \
         patch("foi_ods_crawler.collect_batches", return_value=([], [])):
        data = crawl(args, progress_callback=seen.append)
    stages = [x["stage"] for x in seen]
    assert stages[0] == "preflight" and stages[-1] == "finished"
    assert {"querying", "downloading", "validating"} <= set(stages)
    assert all(x["downloads_total"] is None for x in seen if x["stage"] == "querying")
    assert data["records"] == []


def test_legacy_pdf_paths_follow_data_root_outside_original_cwd(tmp_path, monkeypatch):
    from tests.test_foi_ods_scope import ScopeAuditTests
    from foi_ods_crawler import run_scope_preflight
    from datetime import date
    fixture = ScopeAuditTests()
    metadata_dir, _ = fixture.make_collection(tmp_path / "original")
    other = tmp_path / "elsewhere"
    other.mkdir()
    monkeypatch.chdir(other)
    args = parse_args(["--roc-year", "115", "--output-root", str(metadata_dir.parent),
                       "--document-types", "decision", "--overlap-policy", "missing-only"])
    audit = run_scope_preflight(args, start=date(2026, 1, 1), end=date(2026, 12, 31))
    assert audit["valid_existing_pdf_count"] == 1
    assert args.repair_record_ids == {"missing"}
