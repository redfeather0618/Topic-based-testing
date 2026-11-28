"""以公開格式的合成資料驗證索引行為，不連官方網站。"""
import json
import pytest
from foi_api.catalog import Catalog
from foi_api.models import DocumentFilters, ApiError


def record(key, day="115.01.02", at="2026-01-10T00:00:00Z", category="100"):
    return {"record_id": key, "case_number": f"115年評字第{key}號",
            "decision_date": day, "decision_category": {"value": category, "label": "不受理決定書"},
            "dispute_type": {"label": "條款解釋"}, "crawl_batch": {"roc_year": 115},
            "source": {"pdf_url": f"https://ods.foi.org.tw/download.aspx?article={key}"},
            "crawl": {"crawled_at": at}, "local_files": {"pdf_path": "C:/private/file.pdf"}}


def write(path, records):
    path.write_text(json.dumps({"query": {"roc_year": 115}, "records": records,
                               "validation": {"complete": True}}), encoding="utf-8")


def test_deduplicate_sort_filter_and_paginate(tmp_path):
    write(tmp_path / "a.json", [record("1"), record("2", "115.02.01"), record("3", "unknown")])
    newest = record("1", "115.03.01", "2026-04-01T00:00:00Z")
    write(tmp_path / "b.json", [newest, record("4", "115.02.01", category="I03")])
    (tmp_path / "x.checkpoint.json").write_text("broken")
    catalog = Catalog(tmp_path)
    page = catalog.list_documents(DocumentFilters(page_size=2))
    assert page.total == 4
    assert [r.id for r in page.items] == ["1", "2"]
    assert page.items[0].decision_date.isoformat() == "2026-03-01"
    assert "private" not in page.model_dump_json()
    assert [r.id for r in catalog.list_documents(DocumentFilters(page=2, page_size=2)).items] == ["4", "3"]
    assert catalog.list_documents(DocumentFilters(document_type="decision")).total == 1
    assert catalog.list_documents(DocumentFilters(roc_year=114)).total == 0
    assert catalog.list_documents(DocumentFilters(case_number="第2", dispute_category="條款解釋")).total == 1
    assert catalog.get_document("1").id == "1"
    with pytest.raises(ApiError) as err:
        catalog.get_document("missing")
    assert err.value.status == 404


def test_corruption_preserves_old_index_but_first_load_fails(tmp_path):
    path = tmp_path / "a.json"
    write(path, [record("1")])
    catalog = Catalog(tmp_path)
    assert catalog.list_documents(DocumentFilters()).total == 1
    path.write_text("broken", encoding="utf-8")
    page = catalog.list_documents(DocumentFilters())
    assert page.catalog_stale and page.total == 1
    with pytest.raises(ApiError) as err:
        Catalog(tmp_path).list_documents(DocumentFilters())
    assert err.value.status == 503


def test_empty_index_and_stable_tie(tmp_path):
    catalog = Catalog(tmp_path)
    assert catalog.list_documents(DocumentFilters()).total == 0
    a, b = record("1"), record("1")
    a["case_number"], b["case_number"] = "先", "後"
    write(tmp_path / "a.json", [a])
    write(tmp_path / "b.json", [b])
    assert catalog.get_document("1").case_number == "先"


@pytest.mark.parametrize("values", [{"page": 0}, {"page_size": 101}, {"document_type": "all"}])
def test_invalid_filters(values):
    with pytest.raises(ValueError):
        DocumentFilters(**values)
