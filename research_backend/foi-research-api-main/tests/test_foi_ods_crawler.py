from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import requests
from bs4 import BeautifulSoup

from foi_ods_crawler import (
    CheckpointStore,
    DateRange,
    SourceOption,
    batch_key,
    date_range_chunks,
    dedupe_records,
    default_paths,
    detect_batch_status,
    download_all_pdfs,
    month_ranges,
    normalize_pdf_link,
    parse_args,
    parse_records,
    planned_local_files,
    response_text,
    safe_path_component,
)


class CrawlerUnitTests(unittest.TestCase):
    def test_response_text_prefers_declared_charset(self) -> None:
        response = requests.Response()
        response._content = "115年評字第000001號".encode("utf-8")
        response.encoding = "utf-8"
        self.assertEqual(response_text(response), "115年評字第000001號")

    def test_normalize_pdf_link_trims_article(self) -> None:
        url, article = normalize_pdf_link(" download.aspx?article=1150000123%20%20 ")
        self.assertEqual(article, "1150000123")
        self.assertEqual(url, "https://ods.foi.org.tw/download.aspx?article=1150000123")

    def test_date_range_chunks_cover_without_overlap(self) -> None:
        chunks = date_range_chunks(DateRange(date(2026, 1, 1), date(2026, 1, 17)), 7)
        self.assertEqual(
            chunks,
            [
                DateRange(date(2026, 1, 1), date(2026, 1, 7)),
                DateRange(date(2026, 1, 8), date(2026, 1, 14)),
                DateRange(date(2026, 1, 15), date(2026, 1, 17)),
            ],
        )

    def test_month_ranges_cross_month_boundary(self) -> None:
        ranges = month_ranges(date(2026, 1, 20), date(2026, 3, 5))
        self.assertEqual(
            ranges,
            [
                DateRange(date(2026, 1, 20), date(2026, 1, 31)),
                DateRange(date(2026, 2, 1), date(2026, 2, 28)),
                DateRange(date(2026, 3, 1), date(2026, 3, 5)),
            ],
        )

    def test_detect_no_results(self) -> None:
        soup = BeautifulSoup(
            '<div id="cph_content_noShow" class="results-msg">查無資料</div>', "html.parser"
        )
        status = detect_batch_status(soup)
        self.assertEqual(status["status"], "no_results")
        self.assertEqual(status["result_count_reported"], 0)

    def test_detect_over_limit(self) -> None:
        soup = BeautifulSoup(
            '<div id="cph_content_result_msg" class="results-msg">每次最多顯示100筆，目前共168筆</div>',
            "html.parser",
        )
        status = detect_batch_status(soup)
        self.assertEqual(status["status"], "needs_split")
        self.assertEqual(status["visible_limit"], 100)
        self.assertEqual(status["result_count_reported"], 168)

    def test_parse_records_excludes_summary_row(self) -> None:
        soup = BeautifulSoup(
            """
            <div id="cph_content_PnShowResult">
              <table>
                <tr><th>序號</th><th>評議類別</th><th>評議字號</th><th>日期</th><th>類型</th></tr>
                <tr>
                  <td>1</td><td>不受理決定書</td>
                  <td><a href="download.aspx?article=1150000001  ">115年評字第000001號</a></td>
                  <td>115.01.02</td><td>申請不合程式</td>
                </tr>
                <tr class="summary"><td colspan="5">摘要文字</td></tr>
              </table>
            </div>
            """,
            "html.parser",
        )
        query_context = {
            "decision_result": {"value": "0", "label": "全部"},
            "industry": {"value": "I01", "label": "保險業"},
            "industry_subcategory": {
                "parent_value": "I01",
                "parent_label": "保險業",
                "value": "001",
                "label": "人壽保險",
            },
        }
        batch = {
            "roc_year": 115,
            "batch_key": "test",
            "date_from": {"roc_year": 115, "month": 1, "day": 1},
            "date_to": {"roc_year": 115, "month": 1, "day": 31},
        }
        records = parse_records(
            soup,
            category=SourceOption("100", "不受理決定書"),
            query_context=query_context,
            batch_context=batch,
            crawled_at="2026-09-01T00:00:00+00:00",
            dispute_filter=SourceOption("0", "請選擇"),
            dispute_label_values={"申請不合程式": "100001"},
            pdf_root=Path("data/foi_ods/pdfs"),
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["record_id"], "1150000001")
        self.assertEqual(records[0]["result_row"]["keyword_context"], "摘要文字")
        self.assertIn(
            "\\不受理決定書\\申請不合程式\\",
            records[0]["local_files"]["planned_pdf_path"],
        )

    def test_planned_path_uses_source_labels_and_sanitizes_windows_separator(self) -> None:
        local_files = planned_local_files(
            case_number="115年評字第000001號",
            roc_year=115,
            category_label="評議決定書",
            dispute_type_label="年金/滿期金給付",
            pdf_root=Path("data/foi_ods/pdfs"),
        )
        self.assertEqual(
            local_files["planned_pdf_path"],
            str(
                Path("data/foi_ods/pdfs")
                / "roc115"
                / "評議決定書"
                / "年金_滿期金給付"
                / "115年評字第000001號.pdf"
            ),
        )

    def test_safe_path_component_handles_reserved_windows_name(self) -> None:
        self.assertEqual(safe_path_component("CON"), "_CON")

    def test_dedupe_uses_source_article_not_case_number(self) -> None:
        records = [
            {
                "record_id": "a1",
                "case_number": "同一案號",
                "decision_date": "115.01.01",
                "decision_category": {"value": "100"},
                "source": {"pdf_url": "u1"},
            },
            {
                "record_id": "a2",
                "case_number": "同一案號",
                "decision_date": "115.01.01",
                "decision_category": {"value": "I03"},
                "source": {"pdf_url": "u2"},
            },
            {
                "record_id": "a1",
                "case_number": "同一案號",
                "decision_date": "115.01.01",
                "decision_category": {"value": "100"},
                "source": {"pdf_url": "u1"},
            },
        ]
        deduped, duplicate_count = dedupe_records(records)
        self.assertEqual(len(deduped), 2)
        self.assertEqual(duplicate_count, 1)

    def test_checkpoint_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "checkpoint.json"
            store = CheckpointStore(path, resume=True)
            key = batch_key(
                DateRange(date(2026, 1, 1), date(2026, 1, 31)),
                SourceOption("I03", "評議決定書"),
                SourceOption("0", "請選擇"),
            )
            store.put(key, [{"record_id": "1"}], {"status": "ok"})
            restored = CheckpointStore(path, resume=True).get(key)
            self.assertIsNotNone(restored)
            records, batch = restored or ([], {})
            self.assertEqual(records[0]["record_id"], "1")
            self.assertTrue(batch["from_checkpoint"])

    def test_cli_defaults_to_both_document_types_and_full_year(self) -> None:
        args = parse_args([])
        self.assertEqual(args.roc_year, 115)
        self.assertEqual(args.document_types, "all")
        self.assertEqual((args.start_month, args.start_day), (1, 1))
        self.assertEqual((args.end_month, args.end_day), (12, 31))
        self.assertFalse(args.metadata_only)
        self.assertEqual(args.overlap_policy, "ask")

    def test_cli_allows_user_to_change_roc_year(self) -> None:
        args = parse_args(["--roc-year", "114", "--overlap-policy", "missing-only"])
        self.assertEqual(args.roc_year, 114)
        self.assertEqual(args.overlap_policy, "missing-only")
        self.assertIn("roc114", args.output.name)

    def test_default_paths_do_not_mix_document_types_or_partial_ranges(self) -> None:
        all_output, _, _, _ = default_paths(115, Path("data/foi_ods"))
        decision_output, _, _, _ = default_paths(
            115,
            Path("data/foi_ods"),
            document_types="decision",
            start_month=1,
            start_day=1,
            end_month=3,
            end_day=31,
        )
        self.assertNotEqual(all_output, decision_output)
        self.assertIn("decision_documents_0101_0331", decision_output.name)

    def test_missing_only_repairs_only_records_flagged_by_preflight(self) -> None:
        records = [
            {
                "record_id": record_id,
                "case_number": record_id,
                "source": {"pdf_url": f"https://example.test/{record_id}.pdf"},
                "local_files": {"planned_pdf_path": f"{record_id}.pdf"},
                "crawl": {},
            }
            for record_id in ("valid", "invalid")
        ]
        fake_info = {
            "status": "skipped_existing",
            "bytes": 10,
            "sha256": "a" * 64,
            "content_type": None,
            "downloaded_at": None,
        }
        with patch("foi_ods_crawler.download_pdf", return_value=fake_info) as mocked:
            result = download_all_pdfs(
                client=object(),
                data={"records": records},
                metadata_path=Path("unused.json"),
                overwrite=False,
                progress_every=0,
                repair_record_ids={"invalid"},
            )
        self.assertEqual(result["success_count"], 2)
        self.assertFalse(mocked.call_args_list[0].kwargs["overwrite"])
        self.assertTrue(mocked.call_args_list[1].kwargs["overwrite"])


if __name__ == "__main__":
    unittest.main()
