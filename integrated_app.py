"""Single-process web entry point for the citizen and professional portals."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles


PROJECT_ROOT = Path(__file__).resolve().parent
RESEARCH_BACKEND_ROOT = PROJECT_ROOT / "research_backend" / "foi-research-api-main"
PROFESSIONAL_ROOT = PROJECT_ROOT / "professional"
STATISTICS_ROOT = PROJECT_ROOT / "outputs" / "statistics-2026-11-28"

for required in (RESEARCH_BACKEND_ROOT, PROFESSIONAL_ROOT, STATISTICS_ROOT):
    if not required.is_dir():
        raise RuntimeError(f"整合網站缺少必要目錄：{required}")

# Load the API directly from the supplied latest source archive without copying
# or overwriting the existing citizen-screening package.
sys.path.insert(0, str(RESEARCH_BACKEND_ROOT))

from foi_api.app import create_app  # noqa: E402
from foi_api.config import Settings  # noqa: E402
from main import analyze_dispute, export_application, read_index, serve_application_template  # noqa: E402
from screening_api import router as screening_router  # noqa: E402


app = create_app(Settings.from_env())
app.title = "金融消費評議整合網站與研究 API"

# Re-register the existing citizen routes explicitly. This works with both the
# traditional APIRoute layout and recent FastAPI versions that defer included
# routers through internal wrapper objects.
app.add_api_route("/", read_index, methods=["GET"], response_class=HTMLResponse, include_in_schema=False)
app.add_api_route("/template.docx", serve_application_template, methods=["GET"], response_class=FileResponse, include_in_schema=False)
app.include_router(screening_router)
app.add_api_route("/api/v1/analyze", analyze_dispute, methods=["POST"])
app.add_api_route("/api/v1/export-application", export_application, methods=["POST"])

@app.get("/professional", include_in_schema=False)
def professional_root() -> RedirectResponse:
    return RedirectResponse(url="/professional/", status_code=307)


app.mount("/professional", StaticFiles(directory=PROFESSIONAL_ROOT, html=True), name="professional")
app.mount("/statistics", StaticFiles(directory=STATISTICS_ROOT), name="statistics")
