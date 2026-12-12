import sys
import unittest
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from fastapi.exceptions import RequestValidationError  # noqa: E402
from main import app, serve_application_template  # noqa: E402
from screening_api import ScreeningRequest, screen_case  # noqa: E402


class ScreeningApiTests(unittest.TestCase):
    def test_returns_only_five_enabled_codes_and_keeps_unknowns(self):
        request = ScreeningRequest(
            application_date=date(2026, 11, 15),
            has_complained=True,
            complaint_date=date(2026, 10, 1),
            business_replied=False,
        )
        result = screen_case(request)
        self.assertEqual(result["scope"], ["R03", "R04", "R05", "R07", "R08"])
        verdicts = {item["code"]: item["verdict"] for item in result["results"]}
        self.assertEqual(verdicts["R03"], "無此障礙")
        for code in ("R04", "R05", "R07", "R08"):
            self.assertEqual(verdicts[code], "資料不足")

    def test_validates_calendar_dates(self):
        with self.assertRaises(ValueError):
            ScreeningRequest(application_date="not-a-date")

    def test_current_page_maps_unavailable_facts_to_unknown(self):
        page = (PROJECT_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn("fetch('/api/v1/screening'", page)
        self.assertIn("screeningRuleList", page)
        self.assertIn("./professional/analysis_main.csv", page)
        self.assertIn("./professional/llm_cases.csv", page)
        self.assertIn("complaint_received_date: formData.hasComplained ? (formData.complaintReceivedDate || null) : null", page)
        self.assertIn("business_reply_date: formData.hasComplained && formData.replyStatus !== 'not_replied'", page)
        self.assertIn("prior_evaluation: formData.priorEvaluation || null", page)
        self.assertIn("proceedings: proceedings", page)
        self.assertNotIn("function evaluateStatutoryRules", page)

    def test_complete_facts_resolve_all_five_rules(self):
        result = screen_case(ScreeningRequest(
            application_date=date(2026, 11, 15),
            has_complained=True,
            complaint_date=date(2026, 10, 10),
            complaint_received_date=date(2026, 10, 10),
            business_replied=True,
            business_reply_date=date(2026, 10, 30),
            reply_received_date=date(2026, 10, 30),
            prior_evaluation="未曾申請過評議",
            proceedings=[],
        ))
        verdicts = {item["code"]: item["verdict"] for item in result["results"]}
        for code in ("R03", "R04", "R05", "R07", "R08"):
            self.assertEqual(verdicts[code], "無此障礙")

    def test_no_complaint_is_sent_to_engine_as_a_known_no(self):
        result = screen_case(ScreeningRequest(
            application_date=date(2026, 11, 15), has_complained=False
        ))
        r03 = next(item for item in result["results"] if item["code"] == "R03")
        self.assertEqual(r03["verdict"], "有障礙")

    def test_mounts_screening_route(self):
        self.assertIn("/api/v1/screening", app.openapi()["paths"])

    def test_application_template_is_served_for_frontend_docx_generation(self):
        response = serve_application_template()
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/vnd.openxmlformats-officedocument.wordprocessingml.document", response.media_type)
        template_path = Path(response.path)
        self.assertTrue(template_path.is_file())
        self.assertTrue(template_path.read_bytes().startswith(b"PK"))


if __name__ == "__main__":
    unittest.main()

