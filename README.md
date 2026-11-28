# 金融消費評議系統

## 快速啟動

在 Windows 檔案總管中雙擊：

- `啟動民眾版.cmd`：開啟一般民眾頁面。
- `啟動專業版.cmd`：開啟金融工作人員頁面。

第一次使用前，若資料夾內沒有 `.venv`，請在專題根目錄開啟 PowerShell 並執行 `.\setup-local.ps1`。服務視窗需保持開啟；停止時按 `Ctrl+C`。專業版的最新 R 碼 API 查詢需貼上該視窗顯示的本機權杖。

網站網址：

- 民眾版：<http://127.0.0.1:8000/>
- 專業版：<http://127.0.0.1:8000/professional/>
- API 文件：<http://127.0.0.1:8000/docs>

## 專題文件

- [整合與操作說明](docs/INTEGRATION.md)
- [專業版 API 說明](docs/DASHBOARD_API.md)
- [系統流程圖](docs/system-flowchart.md)
- [統計活頁簿](outputs/statistics-2026-11-28/五檔案統計分析_20261128.xlsx)
- [評議申請書 PDF](docs/forms/評議申請書.pdf)
- [評議申請書 Word 檔](docs/forms/評議申請書.docx)

## 資料夾用途

- `index.html`、`main.py`、`screening_api.py`：民眾版頁面與既有檢核 API。
- `integrated_app.py`、`start-local.ps1`、`open-portal.ps1`：整合服務與本機啟動。
- `professional/`：專業版頁面及其 CSV 資料。
- `foi_screening/`：五碼程序檢核引擎。
- `research_backend/`：研究 API 與爬蟲原始專案。
- `outputs/`：案件資料及統計活頁簿；請保留原始資料。
- `tests/`：整合、API 與啟動流程檢查。
- `.venv/`：本機 Python 環境，啟動器會使用，請勿刪除。

專業版 CSV 圖表與固定統計活頁簿使用提供的資料快照；最新 R 碼查詢則讀取案件 API 資料。兩者是不同資料來源，新增 API 資料不會自動更新固定統計圖表。
