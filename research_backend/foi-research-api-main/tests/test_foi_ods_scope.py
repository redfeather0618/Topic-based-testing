from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from foi_ods_scope import (
    RequestedScope,
    audit_requested_scope,
    build_collection_registry,
    resolve_overlap_action,
)


class ScopeAuditTests(unittest.TestCase):
    def make_collection(self, root: Path) -> tuple[Path, Path]:
        metadata_dir = root / "data" / "foi_ods" / "metadata"
        pdf_path = root / "data" / "foi_ods" / "pdfs" / "roc115" / "評議決定書" / "A.pdf"
        pdf_path.parent.mkdir(parents=True)
        pdf_bytes = b"%PDF-1.4\nvalid test\n"
        pdf_path.write_bytes(pdf_bytes)
        data = {
            "query": {
                "roc_year": 115,
                "date_range": {
                    "date_from": {"roc_year": 115, "month": 1, "day": 1},
                    "date_to": {"roc_year": 115, "month": 12, "day": 31},
                },
                "decision_categories": [
                    {"value": "100", "label": "不受理決定書"},
                    {"value": "I03", "label": "評議決定書"},
                ],
                "industry": {"value": "I01", "label": "保險業"},
                "industry_subcategory": {"value": "001", "label": "人壽保險"},
            },
            "records": [
                {
                    "record_id": "valid",
                    "decision_date": "115.01.10",
                    "decision_category": {"value": "I03"},
                    "industry": {"value": "I01"},
                    "industry_subcategory": {"value": "001"},
                    "local_files": {
                        "pdf_path": str(pdf_path.relative_to(root)),
                    },
                    "pdf_download": {"sha256": hashlib.sha256(pdf_bytes).hexdigest()},
                },
                {
                    "record_id": "missing",
                    "decision_date": "115.01.11",
                    "decision_category": {"value": "I03"},
                    "industry": {"value": "I01"},
                    "industry_subcategory": {"value": "001"},
                    "local_files": {"pdf_path": "missing.pdf"},
                    "pdf_download": {"sha256": "0" * 64},
                },
            ],
            "validation": {"complete": False},
            "site_profile": {"update_notice": "測試更新日"},
        }
        metadata_dir.mkdir(parents=True)
        metadata_path = metadata_dir / "collection.json"
        metadata_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        (metadata_dir / "collection.validation.json").write_text(
            json.dumps({"query": data["query"], "records": data["records"]}),
            encoding="utf-8",
        )
        return metadata_dir, metadata_path

    def requested(self, roc_year: int = 115) -> RequestedScope:
        return RequestedScope(
            roc_year=roc_year,
            start=date(roc_year + 1911, 1, 1),
            end=date(roc_year + 1911, 12, 31),
            category_values=("I03",),
            industry_value="I01",
            subcategory_value="001",
        )

    def test_audit_detects_overlap_and_validates_existing_pdfs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata_dir, _ = self.make_collection(root)
            audit = audit_requested_scope(
                metadata_dir=metadata_dir,
                requested=self.requested(),
                project_root=root,
            )
            self.assertTrue(audit["has_overlap"])
            self.assertEqual(audit["overlapping_collection_count"], 1)
            self.assertEqual(audit["known_unique_record_count"], 2)
            self.assertEqual(audit["valid_existing_pdf_count"], 1)
            self.assertEqual(audit["missing_or_invalid_pdf_count"], 1)
            self.assertEqual(audit["_invalid_record_ids"], ["missing"])

    def test_audit_does_not_overlap_a_different_year(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata_dir, _ = self.make_collection(root)
            audit = audit_requested_scope(
                metadata_dir=metadata_dir,
                requested=self.requested(114),
                project_root=root,
            )
            self.assertFalse(audit["has_overlap"])

    def test_registry_excludes_checkpoint_and_validation_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata_dir, metadata_path = self.make_collection(root)
            registry_path = metadata_dir / "collection_registry.json"
            registry = build_collection_registry(
                metadata_dir=metadata_dir,
                registry_path=registry_path,
                project_root=root,
            )
            self.assertEqual(len(registry["collections"]), 1)
            self.assertEqual(registry["collections"][0]["metadata_path"], str(metadata_path))
            self.assertTrue(registry_path.exists())

    def test_overlap_policy_is_safe_for_noninteractive_execution(self) -> None:
        audit = {"has_overlap": True}
        self.assertEqual(
            resolve_overlap_action(policy="ask", audit=audit, interactive=False),
            "abort",
        )
        self.assertEqual(
            resolve_overlap_action(policy="missing-only", audit=audit, interactive=False),
            "missing-only",
        )
        self.assertEqual(
            resolve_overlap_action(policy="redownload", audit=audit, interactive=False),
            "redownload",
        )

    def test_interactive_yes_selects_missing_only(self) -> None:
        action = resolve_overlap_action(
            policy="ask",
            audit={"has_overlap": True},
            interactive=True,
            input_fn=lambda _: "Y",
        )
        self.assertEqual(action, "missing-only")

    def test_explicit_refresh_policy_applies_without_registered_overlap(self) -> None:
        self.assertEqual(
            resolve_overlap_action(
                policy="missing-only", audit={"has_overlap": False}, interactive=False
            ),
            "missing-only",
        )
        self.assertEqual(
            resolve_overlap_action(
                policy="redownload", audit={"has_overlap": False}, interactive=False
            ),
            "redownload",
        )


if __name__ == "__main__":
    unittest.main()
