from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from foi_ods_crawler import (
    PARSER_VERSION,
    is_pdf,
    planned_local_files,
    save_json_atomic,
    sha256_file,
)


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_METADATA = Path("data/foi_ods/metadata/foi_ods_life_roc115_all_decisions.json")
DEFAULT_CHECKPOINT = Path(
    "data/foi_ods/metadata/foi_ods_life_roc115_all_decisions.checkpoint.json"
)
DEFAULT_VALIDATION = Path(
    "data/foi_ods/metadata/foi_ods_life_roc115_all_decisions.validation.json"
)
DEFAULT_ORGANIZATION_REPORT = Path(
    "data/foi_ods/metadata/foi_ods_life_roc115_all_decisions.organization.json"
)
DEFAULT_PDF_ROOT = Path("data/foi_ods/pdfs")
LAYOUT_VERSION = "decision_category_label/dispute_type_label/v1"


class OrganizationError(RuntimeError):
    pass


@dataclass(frozen=True)
class MigrationItem:
    record_id: str
    case_number: str
    category_label: str
    dispute_type_label: str
    source: Path
    destination: Path
    expected_sha256: str


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise OrganizationError(f"JSON root must be an object: {path}")
    return data


def resolve_project_path(value: str | Path, project_root: Path) -> Path:
    path = Path(value)
    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def stored_path(path: Path, project_root: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(project_root.resolve()))
    except ValueError:
        return str(resolved)


def ensure_within(root: Path, path: Path, *, label: str) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_root):
        raise OrganizationError(f"{label} is outside PDF root: {resolved_path}")


def record_roc_year(record: dict[str, Any], data: dict[str, Any]) -> int:
    batch_year = (record.get("crawl_batch") or {}).get("roc_year")
    query_year = (data.get("query") or {}).get("roc_year")
    value = batch_year or query_year
    if not isinstance(value, int):
        raise OrganizationError(f"Missing ROC year for record {record.get('record_id')!r}")
    return value


def target_pdf_path(
    record: dict[str, Any], *, data: dict[str, Any], pdf_root: Path
) -> Path:
    category_label = str((record.get("decision_category") or {}).get("label") or "")
    dispute_label = str((record.get("dispute_type") or {}).get("label") or "")
    case_number = str(record.get("case_number") or "")
    if not category_label or not dispute_label or not case_number:
        raise OrganizationError(
            f"Missing category, dispute type, or case number for {record.get('record_id')!r}"
        )
    planned = planned_local_files(
        case_number=case_number,
        roc_year=record_roc_year(record, data),
        category_label=category_label,
        dispute_type_label=dispute_label,
        pdf_root=pdf_root,
    )["planned_pdf_path"]
    if not planned:
        raise OrganizationError(f"Failed to derive target path for {record.get('record_id')!r}")
    return Path(planned).resolve()


def build_migration_plan(
    data: dict[str, Any], *, project_root: Path, pdf_root: Path
) -> list[MigrationItem]:
    records = data.get("records")
    if not isinstance(records, list):
        raise OrganizationError("Metadata records must be a list.")
    resolved_pdf_root = resolve_project_path(pdf_root, project_root)
    plan: list[MigrationItem] = []
    destinations: dict[Path, str] = {}
    for record in records:
        record_id = str(record.get("record_id") or "")
        case_number = str(record.get("case_number") or "")
        category_label = str((record.get("decision_category") or {}).get("label") or "")
        dispute_label = str((record.get("dispute_type") or {}).get("label") or "")
        local_files = record.get("local_files") or {}
        source_value = local_files.get("pdf_path") or local_files.get("planned_pdf_path")
        if not record_id or not source_value:
            raise OrganizationError(f"Missing record_id or PDF path for {case_number!r}")
        source = resolve_project_path(str(source_value), project_root)
        destination = target_pdf_path(record, data=data, pdf_root=resolved_pdf_root)
        ensure_within(resolved_pdf_root, source, label="Source path")
        ensure_within(resolved_pdf_root, destination, label="Destination path")
        existing_record_id = destinations.get(destination)
        if existing_record_id is not None and existing_record_id != record_id:
            raise OrganizationError(
                f"Destination collision: {destination} for {existing_record_id} and {record_id}"
            )
        destinations[destination] = record_id
        expected_hash = str((record.get("pdf_download") or {}).get("sha256") or "").lower()
        candidate = source if source.exists() else destination
        if not candidate.exists():
            raise OrganizationError(f"Source and destination are both missing: {source}")
        if not is_pdf(candidate):
            raise OrganizationError(f"File is not a valid PDF: {candidate}")
        actual_hash = sha256_file(candidate)
        if expected_hash and actual_hash != expected_hash:
            raise OrganizationError(
                f"Source hash mismatch for {record_id}: expected={expected_hash}, actual={actual_hash}"
            )
        plan.append(
            MigrationItem(
                record_id=record_id,
                case_number=case_number,
                category_label=category_label,
                dispute_type_label=dispute_label,
                source=source,
                destination=destination,
                expected_sha256=expected_hash or actual_hash,
            )
        )
    return plan


def copy_and_verify(items: list[MigrationItem]) -> tuple[int, int]:
    copied = 0
    already_organized = 0
    for item in items:
        if item.destination.exists():
            if not is_pdf(item.destination):
                raise OrganizationError(f"Existing destination is not a PDF: {item.destination}")
            actual_hash = sha256_file(item.destination)
            if actual_hash != item.expected_sha256:
                raise OrganizationError(
                    f"Existing destination hash mismatch: {item.destination}; "
                    f"expected={item.expected_sha256}, actual={actual_hash}"
                )
            already_organized += 1
            continue
        item.destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = item.destination.with_suffix(item.destination.suffix + ".organizing")
        if temporary.exists():
            temporary.unlink()
        try:
            shutil.copy2(item.source, temporary)
            actual_hash = sha256_file(temporary)
            if not is_pdf(temporary) or actual_hash != item.expected_sha256:
                raise OrganizationError(
                    f"Copied file validation failed: {temporary}; "
                    f"expected={item.expected_sha256}, actual={actual_hash}"
                )
            temporary.replace(item.destination)
            copied += 1
        finally:
            if temporary.exists():
                temporary.unlink()
    return copied, already_organized


def update_metadata_paths(
    data: dict[str, Any], *, items: list[MigrationItem], project_root: Path
) -> dict[str, str]:
    destination_by_id = {
        item.record_id: stored_path(item.destination, project_root) for item in items
    }
    for record in data["records"]:
        record_id = str(record["record_id"])
        new_path = destination_by_id[record_id]
        local_files = record.setdefault("local_files", {})
        local_files["planned_pdf_path"] = new_path
        local_files["pdf_path"] = new_path
        record.setdefault("crawl", {})["parser_version"] = PARSER_VERSION
    for sample in (data.get("validation") or {}).get("sample_documents", []):
        record_id = str(sample.get("record_id") or "")
        if record_id in destination_by_id:
            sample["local_pdf_path"] = destination_by_id[record_id]
    storage = data.setdefault("storage", {})
    storage["pdf_layout"] = (
        "roc{year}/{decision_category.label}/"
        "{sanitized_dispute_type.label}/{case_number}.pdf"
    )
    data["parser_version"] = PARSER_VERSION
    return destination_by_id


def update_checkpoint(
    checkpoint: dict[str, Any], *, destination_by_id: dict[str, str]
) -> int:
    updated = 0
    queries = checkpoint.get("queries") or {}
    if not isinstance(queries, dict):
        raise OrganizationError("Checkpoint queries must be an object.")
    for entry in queries.values():
        if not isinstance(entry, dict):
            continue
        for record in entry.get("records") or []:
            record_id = str(record.get("record_id") or "")
            new_path = destination_by_id.get(record_id)
            if not new_path:
                continue
            local_files = record.setdefault("local_files", {})
            local_files["planned_pdf_path"] = new_path
            if local_files.get("pdf_path"):
                local_files["pdf_path"] = new_path
            record.setdefault("crawl", {})["parser_version"] = PARSER_VERSION
            updated += 1
    checkpoint["parser_version"] = PARSER_VERSION
    checkpoint["updated_at"] = now_iso()
    return updated


def update_validation_report(
    validation: dict[str, Any], *, destination_by_id: dict[str, str]
) -> int:
    updated = 0
    for sample in (validation.get("validation") or {}).get("sample_documents", []):
        record_id = str(sample.get("record_id") or "")
        new_path = destination_by_id.get(record_id)
        if new_path:
            sample["local_pdf_path"] = new_path
            updated += 1
    return updated


def remove_known_legacy_files(items: list[MigrationItem]) -> int:
    removed = 0
    for item in items:
        if item.source == item.destination or not item.source.exists():
            continue
        if sha256_file(item.destination) != item.expected_sha256:
            raise OrganizationError(f"Refusing removal; destination hash changed: {item.destination}")
        if sha256_file(item.source) != item.expected_sha256:
            raise OrganizationError(f"Refusing removal; source hash changed: {item.source}")
        item.source.unlink()
        removed += 1
    return removed


def remove_empty_directories(roots: list[Path]) -> list[str]:
    removed: list[str] = []
    for root in roots:
        if not root.exists() or not root.is_dir():
            continue
        directories = sorted(
            (path for path in root.rglob("*") if path.is_dir()),
            key=lambda path: len(path.parts),
            reverse=True,
        )
        for directory in directories:
            if not any(directory.iterdir()):
                directory.rmdir()
                removed.append(str(directory))
        if root.exists() and not any(root.iterdir()):
            root.rmdir()
            removed.append(str(root))
    return removed


def validate_final_layout(items: list[MigrationItem]) -> list[str]:
    errors: list[str] = []
    seen: set[Path] = set()
    for item in items:
        if item.destination in seen:
            errors.append(f"Duplicate destination: {item.destination}")
        seen.add(item.destination)
        if not is_pdf(item.destination):
            errors.append(f"Missing or invalid destination PDF: {item.destination}")
            continue
        actual_hash = sha256_file(item.destination)
        if actual_hash != item.expected_sha256:
            errors.append(
                f"Destination hash mismatch: {item.destination}; "
                f"expected={item.expected_sha256}, actual={actual_hash}"
            )
    return errors


def organize_collection(**kwargs):
    """按實際PDF樹及metadata位置共同鎖定，避免跨入口競爭。"""
    from foi_crawl_lock import CrawlerLock
    from contextlib import ExitStack
    root=Path(kwargs['project_root']).resolve()
    metadata=resolve_project_path(kwargs['metadata_path'],root)
    pdf_root=resolve_project_path(kwargs['pdf_root'],root)
    if pdf_root.name!='pdfs':raise OrganizationError('PDF根必須是資料根/pdfs')
    roots={pdf_root.parent,metadata.parent.parent if metadata.parent.name=='metadata' else metadata.parent}
    with ExitStack() as stack:
        for lock_root in sorted(roots):stack.enter_context(CrawlerLock(lock_root))
        return _organize_collection_unlocked(**kwargs)


def _organize_collection_unlocked(
    *,
    metadata_path: Path,
    checkpoint_path: Path | None,
    validation_path: Path | None,
    organization_report_path: Path,
    pdf_root: Path,
    project_root: Path,
    remove_old: bool,
) -> dict[str, Any]:
    project_root = project_root.resolve()
    metadata_path = resolve_project_path(metadata_path, project_root)
    checkpoint_path = (
        resolve_project_path(checkpoint_path, project_root) if checkpoint_path else None
    )
    validation_path = (
        resolve_project_path(validation_path, project_root) if validation_path else None
    )
    organization_report_path = resolve_project_path(organization_report_path, project_root)
    resolved_pdf_root = resolve_project_path(pdf_root, project_root)

    data = load_json(metadata_path)
    items = build_migration_plan(data, project_root=project_root, pdf_root=resolved_pdf_root)
    copied, already_organized = copy_and_verify(items)
    pre_update_errors = validate_final_layout(items)
    if pre_update_errors:
        raise OrganizationError("; ".join(pre_update_errors))

    destination_by_id = update_metadata_paths(
        data, items=items, project_root=project_root
    )
    checkpoint_records_updated = 0
    checkpoint: dict[str, Any] | None = None
    if checkpoint_path and checkpoint_path.exists():
        checkpoint = load_json(checkpoint_path)
        checkpoint_records_updated = update_checkpoint(
            checkpoint, destination_by_id=destination_by_id
        )
    validation_samples_updated = 0
    validation: dict[str, Any] | None = None
    if validation_path and validation_path.exists():
        validation = load_json(validation_path)
        validation_samples_updated = update_validation_report(
            validation, destination_by_id=destination_by_id
        )

    organized_at = now_iso()
    data["organization"] = {
        "layout_version": LAYOUT_VERSION,
        "organized_at": organized_at,
        "record_count": len(items),
        "copied_count": copied,
        "already_organized_count": already_organized,
        "legacy_files_removed": None,
        "validation_errors": [],
    }
    save_json_atomic(metadata_path, data)
    if checkpoint is not None and checkpoint_path is not None:
        save_json_atomic(checkpoint_path, checkpoint)
    if validation is not None and validation_path is not None:
        validation["organization"] = {
            "layout_version": LAYOUT_VERSION,
            "organized_at": organized_at,
        }
        save_json_atomic(validation_path, validation)

    legacy_removed = remove_known_legacy_files(items) if remove_old else 0
    roc_years = sorted({record_roc_year(record, data) for record in data["records"]})
    legacy_roots = [
        resolved_pdf_root / f"roc{roc_year}" / category_value
        for roc_year in roc_years
        for category_value in ("100", "I03")
    ]
    empty_directories_removed = remove_empty_directories(legacy_roots) if remove_old else []
    final_errors = validate_final_layout(items)
    if final_errors:
        raise OrganizationError("; ".join(final_errors))

    category_counts: dict[str, int] = {}
    dispute_counts: dict[str, int] = {}
    for item in items:
        category_counts[item.category_label] = category_counts.get(item.category_label, 0) + 1
        key = f"{item.category_label}/{item.dispute_type_label}"
        dispute_counts[key] = dispute_counts.get(key, 0) + 1
    completed_at = now_iso()
    data["organization"].update(
        {
            "completed_at": completed_at,
            "legacy_files_removed": legacy_removed,
            "empty_legacy_directories_removed": empty_directories_removed,
        }
    )
    save_json_atomic(metadata_path, data)
    report = {
        "layout_version": LAYOUT_VERSION,
        "organized_at": organized_at,
        "completed_at": completed_at,
        "metadata_path": stored_path(metadata_path, project_root),
        "pdf_root": stored_path(resolved_pdf_root, project_root),
        "record_count": len(items),
        "copied_count": copied,
        "already_organized_count": already_organized,
        "legacy_files_removed": legacy_removed,
        "checkpoint_records_updated": checkpoint_records_updated,
        "validation_samples_updated": validation_samples_updated,
        "category_counts": category_counts,
        "dispute_folder_counts": dispute_counts,
        "destination_validation_errors": final_errors,
        "complete": not final_errors and copied + already_organized == len(items),
    }
    save_json_atomic(organization_report_path, report)
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Reorganize FOI ODS PDFs by source decision-category label and dispute-type label, "
            "verify hashes, and update metadata/checkpoint paths."
        )
    )
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument("--validation", type=Path, default=DEFAULT_VALIDATION)
    parser.add_argument(
        "--organization-report", type=Path, default=DEFAULT_ORGANIZATION_REPORT
    )
    parser.add_argument("--pdf-root", type=Path, default=DEFAULT_PDF_ROOT)
    parser.add_argument("--keep-old", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report = organize_collection(
        metadata_path=args.metadata,
        checkpoint_path=args.checkpoint,
        validation_path=args.validation,
        organization_report_path=args.organization_report,
        pdf_root=args.pdf_root,
        project_root=PROJECT_ROOT,
        remove_old=not args.keep_old,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
