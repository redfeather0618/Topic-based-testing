# 2026-11-28 歷史工作計畫：整合檢查、資料夾整理與系統流程圖

> 歷史計畫備忘，不是目前系統狀態或驗收結果。打勾項目記錄的是當時的計畫標記；現行功能與限制請以 `../system-flowchart.md`、`../INTEGRATION.md` 及目前程式碼為準。

> **For agentic workers:** Execute the checklist in order; preserve source data and user documents.

**Goal:** Verify both web pages, backend endpoints, and statistics delivery; make the project folder easier to navigate; document the system flow.

**Architecture:** Trace the FastAPI entry point through both page routes and the workbook download. Run existing integration checks and inspect source data without changing calculations. Group only non-runtime documentation in `docs/`; retain application code, environment, forms, and datasets unless code proves they can move safely.

**Tech Stack:** Python 3.12, FastAPI/Uvicorn, HTML/CSS/JavaScript, CSV/XLSX, PowerShell, Mermaid.

**Spec:** `../../INTEGRATION.md` and `../../DASHBOARD_API.md`.

## Global Constraints

- Keep the existing local FastAPI service at `127.0.0.1:8000`.
- Preserve case data, source datasets, PDFs, forms, and `.venv`.
- Do not run a live crawl or change statistical calculations during this audit.
- Verify runtime path references before moving files.

## Review Focus

- Citizen page and screening API remain connected.
- Professional page and API use the expected paths and auth behavior.
- Statistics workbook exists, opens, and is served by the configured route.
- Runtime SQLite/lock files are distinguished from persistent data before cleanup.
- Documentation moves do not break runtime or user-facing references.

## Tasks

### Task 1: Trace and verify the integrated application
- [x] Inspect application routes, page assets, API wiring, workbook route, and current data files.
- [x] Run the integration smoke test and relevant frontend/backend checks.
- [x] Report verified paths, test results, and remaining issues.

### Task 2: Simplify the project root without removing project data
- [x] Move only standalone documentation to `docs/` after confirming there are no runtime path references.
- [x] Identify generated caches and runtime state; remove only artifacts proven safe to regenerate.
- [x] Confirm moved documents exist and application routes remain valid.

### Task 3: Add the system flowchart
- [x] Create a Mermaid system flowchart under `docs/` based on verified routes and data sources.
- [x] Link the flowchart from the integration guide.
- [x] Check the final tree and `git diff --check`.
