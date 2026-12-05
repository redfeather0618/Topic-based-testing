# 金融消費評議系統

## 快速啟動

在 Windows 檔案總管中雙擊：

- `啟動民眾版.cmd`：啟動整合服務並開啟民眾版。
- `啟動專業版.cmd`：啟動整合服務並開啟專業版。

第一次使用前，若沒有 `.venv`，請在專題根目錄開啟 PowerShell 並執行 `.\setup-local.ps1`。服務視窗需保持開啟；停止時按 `Ctrl+C`。`.venv` 是本機環境，已由 `.gitignore` 排除，不需要上傳。

本機網址：

- 民眾版：<http://127.0.0.1:8000/>
- 專業版：<http://127.0.0.1:8000/professional/>
- API 文件：<http://127.0.0.1:8000/docs>

## 專題文件

- [系統流程與技術說明](docs/system-flowchart.md)
- [資料夾結構與清理紀錄](docs/PROJECT_STRUCTURE.md)
- [系統整合與本機操作](docs/INTEGRATION.md)
- [專業版資料來源與本機研究 API](docs/DASHBOARD_API.md)
- [統計活頁簿](outputs/statistics-2026-11-28/五檔案統計分析_20261128.xlsx)
- [評議申請書 PDF](docs/forms/評議申請書.pdf)
- [評議申請書 Word 檔](docs/forms/評議申請書.docx)

## 資料夾導覽

- `index.html`、`main.py`、`screening_api.py`、`foi_screening/`：民眾版與五項程序檢核。
- `integrated_app.py`、`research_backend/foi-research-api-main/`：本機整合入口及研究 API。
- `professional/`：專業版頁面與 14 份 CSV 快照。
- `outputs/`：本機研究 API 資料根與固定統計活頁簿；完整用途見結構說明。
- `docs/`：操作文件、流程圖、表單及歷次計畫。
- `tests/`：已有檢查；`integration_smoke.py` 的專業版斷言尚未跟上目前 14 份 CSV 的頁面，執行狀態見[整合說明](docs/INTEGRATION.md)。
- 根目錄 `*.cmd`、`*.ps1`：Windows 本機啟動與環境準備工具。

不要刪除 `outputs/foi-crawl-114-2025-02-07/` 或 `template.docx`：前者是本機 API 設定的資料根，後者供民眾版產生申請書。Python `__pycache__/` 只是可重建快取，已清理。`site/` 目前為空且沒有程式引用，但 Windows 回報該目錄被其他程序占用，本次先保留。

## 專業版資料與 API 邊界

專業版從 `professional/` 同層 CSV 載入資料，在瀏覽器完成案件搜尋、統計和 CSV 匯出。這 14 份資料是靜態快照；頁面目前沒有呼叫 R 碼研究 API。

本機 FastAPI 另提供民眾版五碼檢核和研究 API。`start-local.ps1` 把研究 API 資料根設為 `outputs/foi-crawl-114-2025-02-07/`，並在服務視窗顯示每次啟動新產生的 Bearer 權杖。一般開啟網頁不會自動新增爬取任務。

## GitHub Pages

若儲存庫 Pages 設定使用根目錄發布，靜態頁面網址為：

- 民眾版：<https://redfeather0618.github.io/Topic-based-testing/>
- 專業版：<https://redfeather0618.github.io/Topic-based-testing/professional/>

Pages 可提供已發布的 HTML、CSV、Word 模板等靜態檔案，不會執行 Python、Uvicorn、FastAPI、爬蟲或本機資料庫。專業版靜態 CSV 功能可在資料檔已發布時於瀏覽器運作；民眾版表單 JavaScript 仍會執行，但需要 FastAPI 的五碼檢核無法連到本機服務，頁面會顯示 API 無法連線。研究 API 若要線上使用，必須另行部署後端與權杖/CORS/HTTPS 設定。

目前統計活頁簿在本機透過 `/statistics/` 靜態路徑提供，專業版頁面本身沒有直接下載此活頁簿的按鈕；頁面上的「匯出統計報表」會產生 CSV。
