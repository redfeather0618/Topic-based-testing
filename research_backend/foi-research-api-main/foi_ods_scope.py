from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable


REGISTRY_SCHEMA_VERSION = "1.0"
IGNORED_METADATA_SUFFIXES = (
    ".checkpoint.json",
    ".organization.json",
    ".validation.json",
)


@dataclass(frozen=True)
class RequestedScope:
    roc_year: int
    start: date
    end: date
    category_values: tuple[str, ...]
    industry_value: str
    subcategory_value: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "roc_year": self.roc_year,
            "date_from": self.start.isoformat(),
            "date_to": self.end.isoformat(),
            "decision_category_values": list(self.category_values),
            "industry_value": self.industry_value,
            "subcategory_value": self.subcategory_value,
        }


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def load_json(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def is_collection_metadata(path: Path, data: dict[str, Any]) -> bool:
    if path.name == "collection_registry.json" or path.name.endswith(IGNORED_METADATA_SUFFIXES):
        return False
    return isinstance(data.get("query"), dict) and isinstance(data.get("records"), list)


def collection_metadata_files(metadata_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    if not metadata_dir.exists():
        return []
    result: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(metadata_dir.glob("*.json")):
        data = load_json(path)
        if data is not None and is_collection_metadata(path, data):
            result.append((path, data))
    return result


def query_date(query: dict[str, Any], key: str) -> date | None:
    value = (query.get("date_range") or {}).get(key)
    if not isinstance(value, dict):
        return None
    try:
        roc_year = int(value["roc_year"])
        return date(roc_year + 1911, int(value["month"]), int(value["day"]))
    except (KeyError, TypeError, ValueError):
        return None


def parse_roc_decision_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().replace("/", ".").replace("-", ".")
    parts = normalized.split(".")
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[0]) + 1911, int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def resolved_local_path(value: Any, project_root: Path, data_root: Path | None = None) -> Path | None:
    if not value:
        return None
    path = Path(str(value))
    if path.is_absolute():
        return path
    # 舊版記錄以專案為基準；移轉資料目錄後只重定位已知的 PDF 前綴。
    parts = str(value).replace("\\", "/").split("/")
    if data_root is not None and parts[:3] == ["data", "foi_ods", "pdfs"] and ".." not in parts:
        return data_root.joinpath(*parts[2:])
    return project_root / path


def is_pdf(path: Path | None) -> bool:
    if path is None:
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(5) == b"%PDF-"
    except OSError:
        return False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_record_pdf(record: dict[str, Any], project_root: Path, data_root: Path | None = None) -> tuple[bool, str]:
    local_files = record.get("local_files") or {}
    path = resolved_local_path(
        local_files.get("pdf_path") or local_files.get("planned_pdf_path"), project_root, data_root
    )
    if not is_pdf(path):
        return False, "missing_or_invalid_pdf"
    expected_hash = (record.get("pdf_download") or {}).get("sha256")
    if expected_hash and sha256_file(path) != expected_hash:
        return False, "sha256_mismatch"
    return True, "valid"


def query_scope(data: dict[str, Any]) -> dict[str, Any] | None:
    query = data.get("query") or {}
    start = query_date(query, "date_from")
    end = query_date(query, "date_to")
    categories = query.get("decision_categories") or []
    category_values = [
        str(item.get("value"))
        for item in categories
        if isinstance(item, dict) and item.get("value") is not None
    ]
    industry = query.get("industry") or {}
    subcategory = query.get("industry_subcategory") or {}
    if start is None or end is None or not category_values:
        return None
    return {
        "roc_year": query.get("roc_year"),
        "date_from": start,
        "date_to": end,
        "decision_category_values": category_values,
        "decision_categories": categories,
        "industry_value": industry.get("value"),
        "industry_label": industry.get("label"),
        "subcategory_value": subcategory.get("value"),
        "subcategory_label": subcategory.get("label"),
    }


def scopes_overlap(existing: dict[str, Any], requested: RequestedScope) -> bool:
    try:
        same_year = int(existing.get("roc_year")) == requested.roc_year
    except (TypeError, ValueError):
        same_year = False
    return bool(
        same_year
        and existing.get("industry_value") == requested.industry_value
        and existing.get("subcategory_value") == requested.subcategory_value
        and set(existing.get("decision_category_values") or [])
        & set(requested.category_values)
        and existing["date_from"] <= requested.end
        and existing["date_to"] >= requested.start
    )


def record_matches_scope(record: dict[str, Any], requested: RequestedScope) -> bool:
    category = (record.get("decision_category") or {}).get("value")
    industry = (record.get("industry") or {}).get("value")
    subcategory = (record.get("industry_subcategory") or {}).get("value")
    decision_date = parse_roc_decision_date(record.get("decision_date"))
    return bool(
        category in requested.category_values
        and industry == requested.industry_value
        and subcategory == requested.subcategory_value
        and decision_date is not None
        and requested.start <= decision_date <= requested.end
    )


def summarize_collection(
    path: Path, data: dict[str, Any], project_root: Path
) -> dict[str, Any] | None:
    scope = query_scope(data)
    if scope is None:
        return None
    valid_pdf_count = 0
    invalid_pdf_count = 0
    category_counts: dict[str, int] = {}
    for record in data.get("records", []):
        category = str((record.get("decision_category") or {}).get("value") or "unknown")
        category_counts[category] = category_counts.get(category, 0) + 1
        valid, _ = validate_record_pdf(record, project_root, path.parent.parent)
        if valid:
            valid_pdf_count += 1
        else:
            invalid_pdf_count += 1
    return {
        "metadata_path": str(path),
        "scope": {
            **scope,
            "date_from": scope["date_from"].isoformat(),
            "date_to": scope["date_to"].isoformat(),
        },
        "record_count": len(data.get("records", [])),
        "record_counts_by_category_value": category_counts,
        "valid_pdf_count": valid_pdf_count,
        "missing_or_invalid_pdf_count": invalid_pdf_count,
        "validation_complete": bool((data.get("validation") or {}).get("complete")),
        "source_update_notice": (data.get("site_profile") or {}).get("update_notice"),
    }


def audit_requested_scope(
    *, metadata_dir: Path, requested: RequestedScope, project_root: Path
) -> dict[str, Any]:
    overlaps: list[dict[str, Any]] = []
    unique_records: dict[str, tuple[dict[str, Any], bool, str]] = {}
    for path, data in collection_metadata_files(metadata_dir):
        scope = query_scope(data)
        if scope is None or not scopes_overlap(scope, requested):
            continue
        matching_records = 0
        valid_count = 0
        invalid_count = 0
        overlap_categories = sorted(
            set(scope["decision_category_values"]) & set(requested.category_values)
        )
        for index, record in enumerate(data.get("records", [])):
            if not record_matches_scope(record, requested):
                continue
            matching_records += 1
            valid, reason = validate_record_pdf(record, project_root, path.parent.parent)
            valid_count += int(valid)
            invalid_count += int(not valid)
            identity = str(
                record.get("record_id")
                or (record.get("source") or {}).get("pdf_url")
                or f"{path}:{index}"
            )
            previous = unique_records.get(identity)
            if previous is None or (not previous[1] and valid):
                unique_records[identity] = (record, valid, reason)
        overlaps.append(
            {
                "metadata_path": str(path),
                "existing_date_from": scope["date_from"].isoformat(),
                "existing_date_to": scope["date_to"].isoformat(),
                "overlap_category_values": overlap_categories,
                "matching_record_count": matching_records,
                "valid_pdf_count": valid_count,
                "missing_or_invalid_pdf_count": invalid_count,
                "validation_complete": bool((data.get("validation") or {}).get("complete")),
            }
        )
    valid_unique = sum(1 for _, valid, _ in unique_records.values() if valid)
    invalid_unique = len(unique_records) - valid_unique
    return {
        "audited_at": now_iso(),
        "requested_scope": requested.to_dict(),
        "has_overlap": bool(overlaps),
        "overlapping_collection_count": len(overlaps),
        "known_unique_record_count": len(unique_records),
        "valid_existing_pdf_count": valid_unique,
        "missing_or_invalid_pdf_count": invalid_unique,
        "overlaps": overlaps,
        # 供本次執行選擇性修復；呼叫端在寫入公開 metadata 前會移除。
        "_invalid_record_ids": sorted(
            identity for identity, (_, valid, _) in unique_records.items() if not valid
        ),
    }


def resolve_overlap_action(
    *,
    policy: str,
    audit: dict[str, Any],
    interactive: bool,
    input_fn: Callable[[str], str] = input,
) -> str:
    if not audit.get("has_overlap"):
        if policy in {"missing-only", "redownload"}:
            return policy
        return "continue"
    if policy in {"missing-only", "abort", "redownload"}:
        return policy
    if policy != "ask":
        raise ValueError(f"Unsupported overlap policy: {policy}")
    if not interactive:
        return "abort"
    for _ in range(3):
        answer = input_fn(
            "偵測到重疊範圍。是否重新查詢網站，並只下載新增、缺少或無效的 PDF？ [Y/n] "
        ).strip().lower()
        if answer in {"", "y", "yes", "是"}:
            return "missing-only"
        if answer in {"n", "no", "否"}:
            return "abort"
        print("請輸入 Y（只補新增/缺少）或 N（中止）。", flush=True)
    return "abort"


def save_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def build_collection_registry(
    *, metadata_dir: Path, registry_path: Path, project_root: Path
) -> dict[str, Any]:
    collections: list[dict[str, Any]] = []
    for path, data in collection_metadata_files(metadata_dir):
        summary = summarize_collection(path, data, project_root)
        if summary is not None:
            collections.append(summary)
    registry = {
        "schema_version": REGISTRY_SCHEMA_VERSION,
        "generated_at": now_iso(),
        "metadata_directory": str(metadata_dir),
        "collections": collections,
    }
    save_json_atomic(registry_path, registry)
    return registry
