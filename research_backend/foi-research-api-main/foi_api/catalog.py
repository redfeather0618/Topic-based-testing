"""以原子替換的索引提供文件查詢；來源損壞時保留舊快照。"""
import json
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from urllib.parse import urlparse
from foi_ods_scope import parse_roc_decision_date, IGNORED_METADATA_SUFFIXES
from .models import ApiError, DocumentFilters, DocumentPage, DocumentView, utc_now
from foi_storage import source_files


class Catalog:
    def __init__(self, metadata_dir: Path):
        self.directory = metadata_dir.resolve()
        self._lock = RLock()
        self._signature = None
        self._items = None
        self._updated = utc_now()
        self._stale = False

    def _files(self):
        if (self.directory.parent/'registry/sources.json').exists():
            return source_files(self.directory.parent)
        # 保留直接指定metadata目錄與全新空資料庫的既有契約。
        return sorted(p for p in self.directory.glob('*.json')
                      if p.name!='collection_registry.json' and not p.name.endswith(IGNORED_METADATA_SUFFIXES))

    @staticmethod
    def _stamp(value):
        try:
            stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return stamp.replace(tzinfo=stamp.tzinfo or timezone.utc).timestamp()
        except (ValueError, TypeError, OverflowError):
            return float("-inf")

    def refresh(self):
        with self._lock:
            try:
                files = self._files()
                signature = [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files]
                if signature == self._signature:
                    return
                records = {}
                for p in files:
                    data = json.loads(p.read_text(encoding="utf-8-sig"))
                    if not isinstance(data.get("query"), dict) or not isinstance(data.get("records"), list):
                        raise ValueError("來源格式不合法")
                    for raw in data["records"]:
                        category = {"100": "inadmissible", "I03": "decision"}[raw["decision_category"]["value"]]
                        url = raw["source"]["pdf_url"]
                        parsed = urlparse(url)
                        if parsed.scheme != "https" or parsed.hostname != "ods.foi.org.tw" or parsed.username:
                            raise ValueError("不是官方PDF網址")
                        item = DocumentView(
                            id=str(raw["record_id"]), case_number=raw["case_number"],
                            roc_year=data["query"]["roc_year"], document_type=category,
                            document_type_label=raw["decision_category"]["label"],
                            decision_date=parse_roc_decision_date(raw["decision_date"]),
                            decision_date_raw=raw["decision_date"], dispute_category=raw["dispute_type"]["label"],
                            source_pdf_url=url, crawled_at=raw.get("crawl", {}).get("crawled_at"),
                            pdf_download_status=raw.get("pdf_download", {}).get("status"),
                            collection_complete=data.get("validation", {}).get("complete") is True)
                        if not item.id or not item.case_number:
                            raise ValueError("來源缺少識別碼")
                        stamp = self._stamp(item.crawled_at)
                        if item.id not in records or stamp > records[item.id][0]:
                            records[item.id] = (stamp, item)
                # 若讀取途中來源變動，這次不採用混合版本。
                after = [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in self._files()]
                if after != signature:
                    raise ValueError("來源仍在更新")
                items = [entry[1] for entry in records.values()]
                items.sort(key=lambda x: (-(x.decision_date.toordinal() if x.decision_date else 0), x.id))
                self._items, self._signature = items, signature
                self._updated, self._stale = utc_now(), False
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                self._stale = True
                if self._items is None:
                    raise ApiError(503, "catalog_unavailable", "文件索引暫不可用，請聯絡維護者") from None

    def list_documents(self, filters: DocumentFilters) -> DocumentPage:
        with self._lock:
            self.refresh()
            items = [x for x in self._items if
                     (filters.roc_year is None or x.roc_year == filters.roc_year) and
                     (filters.document_type is None or x.document_type == filters.document_type) and
                     (filters.case_number is None or filters.case_number in x.case_number) and
                     (filters.dispute_category is None or filters.dispute_category == x.dispute_category)]
            start = (filters.page - 1) * filters.page_size
            return DocumentPage(items=items[start:start + filters.page_size], total=len(items),
                                page=filters.page, page_size=filters.page_size, catalog_updated_at=self._updated,
                                catalog_stale=self._stale, warnings=["來源更新失敗，目前顯示上次索引"] if self._stale else
                                ([] if self._items else ["尚未載入文件；請核對資料根與來源登錄，空索引不代表本機沒有PDF"]))

    def get_document(self, record_id: str) -> DocumentView:
        with self._lock:
            self.refresh()
            for item in self._items:
                if item.id == record_id:
                    return item
            raise ApiError(404, "document_not_found", "找不到指定文件")
