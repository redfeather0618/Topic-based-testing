# 前後端整合與本機驗收

系統路由與資料來源總覽見[系統流程圖](system-flowchart.md)。

## 整合入口

`integrated_app.py` 是整合後唯一建議的本機啟動入口，由組長最新 `foi-research-api-main.zip` 提供的 FastAPI 做主服務，並掛入既有民眾版首頁及五碼檢核 API。原始 `main.py`、`screening_api.py`、`foi_screening/` 均保留。

| 網址 | 功能 | 資料來源 |
|---|---|---|
| `/` | 民眾版與五碼程序檢核 | 專題原有頁面及五碼引擎 |
| `/professional/` | 專業版資料庫、統計圖表 | ZIP 內 5 份 CSV；新增「最新 R 碼 API」頁籤 |
| `/api/v1/screening` | 民眾版五碼檢核 | 原有 R03、R04、R05、R07、R08 規則 |
| `/api/v1/rcode/results` | 最新 R01–R09 分類結果查詢 | 組長最新 API 及本機資料根 |
| `/api/v1/rcode/summary` | 與列表相同快照的統計 | 同上 |
| `/api/v1/rcode/exports/main.csv` | 篩選後主表下載 | 同一查詢快照 |
| `/statistics/五檔案統計分析_20261128.xlsx` | 下載這次五檔案統計與圖表 | 專題根目錄下的 `../outputs/statistics-2026-11-28` |
| `/docs` | 最新 API 互動文件 | 組長最新 API |

專業版的 CSV 衍生統計與最新 API 分類結果是兩個來源，介面會分開呈現，不會把 LLM 衍生標註與機器 R 碼結果混成同一統計母體。相似案件目前維持專業版原有關鍵字範本；此整合沒有宣稱為語意模型檢索。

## 第一次準備環境

在專題根目錄開啟 PowerShell 並執行：

```powershell
.\setup-local.ps1
```

這會建立專題自己的 `.venv`，並依 `../research_backend/foi-research-api-main/requirements-api.txt` 安裝固定版本，不會安裝到系統 Python。文件規格以 Python 3.12 為準；本機腳本也接受 Python 3.13。

## 雙擊開啟指定版本

在專題資料夾中雙擊 `啟動民眾版.cmd` 或 `啟動專業版.cmd`。啟動器會先確認整合服務是否已運行；若沒有，會另開一個可見的 PowerShell 視窗啟動服務，等服務就緒後再打開選定網頁。若 8000 埠仍被舊服務占用，請在舊的服務視窗按 Ctrl+C 後重試。PowerShell 視窗會顯示本次 API 權杖，專業版查詢時需要使用；停止服務時在該視窗按 Ctrl+C。

## 啟動兩個網站與 API

在專題根目錄開啟 PowerShell，或使用上方雙擊啟動器：

```powershell
.\start-local.ps1
```

啟動腳本將 API 綁定在 `127.0.0.1:8000`，採用專題根目錄下的 `../outputs/foi-crawl-114-2025-02-07` 作為只讀查詢／API 資料來源（相對於專題根目錄，完整位置為 `../outputs/foi-crawl-114-2025-02-07`）。API 啟動本身不會爬資料；不要對 `/api/v1/crawl-jobs` 送出 POST，除非已確認要新增爬取工作。

本機權杖由啟動腳本每次重新產生並只存在該 PowerShell 程序環境。專業版新增的 API 查詢區會要求貼上這次啟動所顯示的權杖；頁面不把它寫入檔案或 `localStorage`。按 Ctrl+C 停止服務；重新啟動時會產生新權杖。

## 自動整合驗收

```powershell
.\.venv\Scripts\python.exe tests\integration_smoke.py
```

此驗收會在暫存資料目錄啟動隔離的本機服務，檢查民眾版、專業版、統計活頁簿、Bearer 權杖、R 碼 API、五碼檢核及 API 文件，不會改寫既有爬蟲資料。

## 手動驗收順序

1. 開啟 `http://127.0.0.1:8000/`，確認民眾版首頁仍可進入「智慧檢測」並取得五碼結果。
2. 由民眾版上方「專業版資料庫」前往 `/professional/`，確認 CSV 資料庫與圖表已載入。
3. 在專業版「大數據統計儀表板」下載統計活頁簿；確認下載檔可開啟。
4. 前往「最新 R 碼 API」，貼上本次權杖，先查全部結果，再試精確案號、R 碼與待確認篩選、翻頁及 CSV 下載。
5. 未貼或貼錯權杖時應顯示授權錯誤；不應自動觸發爬蟲或分類。
6. 開啟 `/docs`，確認五碼檢核和組長 API 路由都在同一服務中。

## 資料口徑與限制

- R01–R09 唯讀 API 以 PDF 版本計數，不等於正式 Case；多案號 PDF 保留其 aliases。
- CSV 專業版及統計活頁簿是這次附檔的資料快照。API 新增資料不會自動改寫這些 CSV 或活頁簿。
- 五碼檢核缺少的事實仍顯示資料不足／人工確認；不補猜值。
- 目前只供同一台電腦本機試用。跨電腦、校內網路或部署前，需另行確認授權的服務網址、Bearer 權杖管理、精確 CORS 來源、HTTPS 與權限設計。
- ZIP 內人工標註統計端點需要另行匯入授權快照；這次提供的 CSV 和主表不會自動冒充人工標註快照。
