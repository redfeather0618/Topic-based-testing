# 系統整合與本機操作

系統結構與資料流見[系統流程圖](system-flowchart.md)；各資料夾用途與保留理由見[資料夾結構說明](PROJECT_STRUCTURE.md)。

## 本機網站入口

| 網址 | 功能與提供者 | 備註 |
|---|---|---|
| `/` | `index.html` 民眾版 | 本機整合服務路由 |
| `/template.docx` | 民眾版申請書 DOCX 範本 | 提供瀏覽器填入表單資料並產生草稿 |
| `/professional/` | `professional/index.html` 專業版 | 14 份同層 CSV 由瀏覽器載入 |
| `/api/v1/screening` | 民眾版五碼檢核 | POST；目前只回傳 R03、R04、R05、R07、R08 |
| `/api/v1/analyze` | `main.py` 現有資格分析路由 | 路由存在；目前首頁 JavaScript 沒有呼叫它 |
| `/api/v1/export-application` | `main.py` 文字草稿路由 | 路由存在；目前申請書下載由瀏覽器填寫 DOCX 模板 |
| `/api/v1/rcode/results`、`summary`、`filter-options`、`review-queue`、`exports/*` | 研究 API | 本機 Bearer 權杖保護；目前專業版 HTML 沒有呼叫 |
| `/statistics/` | 統計活頁簿靜態檔案目錄 | 本機路由；目前專業版 HTML 沒有活頁簿下載按鈕 |
| `/docs` | 整合 FastAPI 的 OpenAPI 文件 | 可查看實際註冊的路由與參數 |

以上表格區分「路由存在」和「網頁實際呼叫」；API 出現在 `/docs` 不代表前端已串接。

## 第一次建立本機環境

在專題根目錄開啟 PowerShell：

```powershell
.\setup-local.ps1
```

此腳本建立或沿用專題自己的 `.venv`，依 `research_backend/foi-research-api-main/requirements-api.txt` 安裝後端依賴。完成後在檔案總管雙擊 `啟動民眾版.cmd` 或 `啟動專業版.cmd`。啟動器會先檢查 `http://127.0.0.1:8000/health`；服務未啟動時才另開 PowerShell 執行 Uvicorn。服務視窗要保持開啟，停止時按 `Ctrl+C`。

直接啟動服務的指令：

```powershell
.\start-local.ps1
```

預設網址：

- 民眾版：<http://127.0.0.1:8000/>
- 專業版：<http://127.0.0.1:8000/professional/>
- API 文件：<http://127.0.0.1:8000/docs>

啟動腳本將服務綁定在 `127.0.0.1`，指定資料根 `outputs/foi-crawl-114-2025-02-07`，並為本機研究 API 產生臨時 Bearer 權杖。權杖每次重啟都會改變。打開一般頁面不會自動新增爬取工作；不要直接呼叫爬取 POST 端點，除非要建立新工作且已確認範圍。

## 程式整合關係

- `integrated_app.py` 以研究 API 的 `create_app(Settings.from_env())` 建立 FastAPI，再加入民眾版首頁、五碼檢核和原有分析/申請書 API，並掛載專業版與統計檔案目錄。
- 民眾版送出智慧檢測時會 POST 至 `/api/v1/screening`，由 `screening_api.py` 呼叫五項規則。表單未詢問的業者實際收件日、業者作成回覆日、前次評議結果及其他程序資料會保留為未知，結果標示資料不足；API 無法連線時不會改用瀏覽器簡化公式代判。
- 民眾版相似案件檢索從 `/professional/analysis_main.csv` 和 `/professional/llm_cases.csv` 載入公開資料；申請書草稿則從 `/template.docx` 載入範本，在瀏覽器端產生 DOCX。
- `professional/index.html` 讀取同目錄的 14 份 CSV，在瀏覽器完成關聯、搜尋、統計與 CSV 報表匯出；它目前不呼叫 R 碼研究 API。
- `main.py` 的 `/api/v1/analyze`、`/api/v1/export-application` 路由目前未由首頁 JavaScript 呼叫；前者保留為舊版簡化判定路由。申請書下載由前端呼叫 `/template.docx` 取得範本後產生 DOCX。
- `outputs/` 的爬蟲資料是本機研究 API 的資料來源；專業版 CSV 和統計活頁簿則是各自保存的快照，不會由 API 自動同步更新。

## GitHub Pages 能做與不能做的事

GitHub Pages 提供靜態檔案，不會啟動 Python、Uvicorn、FastAPI、爬蟲或本機資料庫。已發布的 HTML、CSV、模板文件可以在瀏覽器讀取；依賴 CDN 的前端程式也需要瀏覽器能連線到對應 CDN。

因此：

1. 專業版的靜態 CSV 搜尋與統計在 CSV 和前端檔案已發布時可於瀏覽器運作，但不會拿到本機 API 的即時更新。
2. 民眾版的相似案件檢索與申請書範本可在相關靜態檔案一併發布時載入；五碼檢核需有 `/api/v1/screening` 後端。靜態 Pages 沒有 FastAPI，未另行部署 API 時頁面會明示檢核服務無法連線，不會顯示瀏覽器端替代判定。
3. 若需把 API 接到線上版，需要另行部署後端並配置服務網址、HTTPS、權杖管理和精確 CORS 來源；目前這個資料夾的 Pages 設定不會替代這些工作。
4. 統計活頁簿位於 `outputs/statistics-2026-11-28/`，本機另掛載為 `/statistics/`。Pages 上能否下載取決於該檔是否已納入發布版本；目前專業版 HTML 沒有直接下載該活頁簿的按鈕。

## 既有檢查方式

專題內有 `tests/integration_smoke.py`、`tests/test_screening_api.py` 等既有檢查。不過目前 `tests/integration_smoke.py` 的專業版斷言仍要求頁面含 `portal-api-results`，而檔案清單只驗收五份 CSV；現行 `professional/index.html` 沒有該 API 區塊，並載入 14 份 CSV。因此該 smoke test 的專業版驗收條件與目前頁面版本不一致。執行前應先更新檢查條件；本次未執行測試，也不宣稱它通過。

原有指令如下，更新測試條件後可於專題根目錄執行：

```powershell
.\.venv\Scripts\python.exe tests\integration_smoke.py
```

本次整理只核對程式、路徑及文件內容，沒有執行測試或改動商業規則、資料內容。
