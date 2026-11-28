from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from foi_ods_crawler import PARSER_VERSION, sha256_file
from organize_foi_pdfs import organize_collection


class OrganizerTests(unittest.TestCase):
    def test_organize_collection_migrates_and_updates_json_paths(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project_root = Path(directory)
            old_pdf = (
                project_root
                / "data"
                / "foi_ods"
                / "pdfs"
                / "roc115"
                / "100"
                / "115年評字第000001號.pdf"
            )
            old_pdf.parent.mkdir(parents=True)
            old_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            digest = sha256_file(old_pdf)

            metadata_path = project_root / "metadata.json"
            checkpoint_path = project_root / "checkpoint.json"
            validation_path = project_root / "validation.json"
            report_path = project_root / "organization.json"
            record = {
                "record_id": "1150000001",
                "case_number": "115年評字第000001號",
                "decision_category": {"value": "100", "label": "不受理決定書"},
                "dispute_type": {"value": "00029", "label": "年金/滿期金給付"},
                "crawl_batch": {"roc_year": 115},
                "local_files": {
                    "planned_pdf_path": str(old_pdf.relative_to(project_root)),
                    "pdf_path": str(old_pdf.relative_to(project_root)),
                },
                "pdf_download": {"sha256": digest},
                "crawl": {"parser_version": "foi_ods_life_dual_category_v1"},
            }
            metadata_path.write_text(
                json.dumps(
                    {
                        "parser_version": "foi_ods_life_dual_category_v1",
                        "query": {"roc_year": 115},
                        "storage": {},
                        "records": [record],
                        "validation": {
                            "sample_documents": [
                                {
                                    "record_id": record["record_id"],
                                    "local_pdf_path": record["local_files"]["pdf_path"],
                                }
                            ]
                        },
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            checkpoint_path.write_text(
                json.dumps(
                    {
                        "parser_version": "foi_ods_life_dual_category_v1",
                        "queries": {"q": {"records": [record], "batch": {"status": "ok"}}},
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            validation_path.write_text(
                json.dumps(
                    {
                        "validation": {
                            "sample_documents": [
                                {
                                    "record_id": record["record_id"],
                                    "local_pdf_path": record["local_files"]["pdf_path"],
                                }
                            ]
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            report = organize_collection(
                metadata_path=metadata_path,
                checkpoint_path=checkpoint_path,
                validation_path=validation_path,
                organization_report_path=report_path,
                pdf_root=Path("data/foi_ods/pdfs"),
                project_root=project_root,
                remove_old=True,
            )

            expected_pdf = (
                project_root
                / "data"
                / "foi_ods"
                / "pdfs"
                / "roc115"
                / "不受理決定書"
                / "年金_滿期金給付"
                / "115年評字第000001號.pdf"
            )
            self.assertTrue(expected_pdf.exists())
            self.assertFalse(old_pdf.exists())
            self.assertEqual(sha256_file(expected_pdf), digest)
            self.assertEqual(report["copied_count"], 1)
            self.assertEqual(report["legacy_files_removed"], 1)
            self.assertTrue(report["complete"])

            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            stored_pdf_path = metadata["records"][0]["local_files"]["pdf_path"]
            self.assertEqual(
                stored_pdf_path,
                str(expected_pdf.relative_to(project_root)),
            )
            self.assertEqual(metadata["parser_version"], PARSER_VERSION)
            self.assertEqual(
                metadata["validation"]["sample_documents"][0]["local_pdf_path"],
                stored_pdf_path,
            )

            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["parser_version"], PARSER_VERSION)
            checkpoint_record = checkpoint["queries"]["q"]["records"][0]
            self.assertEqual(
                checkpoint_record["local_files"]["planned_pdf_path"], stored_pdf_path
            )

            validation = json.loads(validation_path.read_text(encoding="utf-8"))
            self.assertEqual(
                validation["validation"]["sample_documents"][0]["local_pdf_path"],
                stored_pdf_path,
            )

            second_report = organize_collection(
                metadata_path=metadata_path,
                checkpoint_path=checkpoint_path,
                validation_path=validation_path,
                organization_report_path=report_path,
                pdf_root=Path("data/foi_ods/pdfs"),
                project_root=project_root,
                remove_old=True,
            )
            self.assertEqual(second_report["copied_count"], 0)
            self.assertEqual(second_report["already_organized_count"], 1)
            self.assertEqual(second_report["legacy_files_removed"], 0)
            self.assertTrue(second_report["complete"])


if __name__ == "__main__":
    unittest.main()
