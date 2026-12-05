# 專業版資料來源與本機研究 API

## 專業版目前如何取得資料

目前提供給瀏覽器的專業版入口是 `professional/index.html`。頁面透過 PapaParse 同目錄載入 14 份 CSV 快照：

- 主資料：`analysis_main.csv`。
- R01–R09 細表：`analysis_R01.csv` 至 `analysis_R09.csv`。
- 衍生資料：`llm_cases.csv`、`llm_rejections.csv`、`llm_surgeries.csv`、`llm_syllogisms.csv`。

頁面以案號和 PDF 首頁案號把資料放到同一案件檢索視圖中，使用瀏覽器 JavaScript 做篩選、分頁、統計與報表匯出；Chart.js 繪製圖表。手動選取 CSV 的功能也在瀏覽器中解析檔案。頁面沒有呼叫 `/api/v1/rcode/*`，因此這些 CSV 統計不會隨本機 API 資料根自動更新。更新網頁快照需更新這 14 份 CSV 並重新發布。

相似案件功能使用輸入詞的字串命中及二字片段命中排序；程式中沒有連接 LLM、向量資料庫或語意搜尋 API。這個結果是候選排序，不能當成正式法律判斷。

## 本機研究 API

`integrated_app.py` 會把研究 API 與民眾版路由組成同一個本機 FastAPI 服務。研究 API 的資料根由 `start-local.ps1` 設定為 `outputs/foi-crawl-114-2025-02-07`。下列結果端點由研究 API提供，必須附上 `Authorization: Bearer <本次啟動權杖>`：

| 方法與路徑 | 用途 |
|---|---|
| `GET /api/v1/rcode/results` | 分頁查詢已保存的 R 碼分類結果與支援篩選 |
| `GET /api/v1/rcode/summary` | 依篩選條件計算同一批文件版本的摘要 |
| `GET /api/v1/rcode/filter-options` | 取得篩選條件可用選項與數量 |
| `GET /api/v1/rcode/review-queue` | 查詢待確認清單；待確認不代表人工簽核 |
| `GET /api/v1/rcode/exports/main.csv` | 匯出符合條件的主表 CSV |
| `GET /api/v1/rcode/exports/review.csv` | 匯出待確認 CSV |

服務視窗每次啟動會顯示一個新產生的本機權杖；服務重啟後要使用新值。請勿把權杖寫入網頁、提交至 Git 或貼在公開位置。API 全部路由和欄位以正在執行的 `/docs` 及後端契約文件為準：[`readonly-results-api.md`](../research_backend/foi-research-api-main/docs/readonly-results-api.md)、[`frontend-contract.md`](../research_backend/foi-research-api-main/docs/frontend-contract.md)。

這些端點是可供 API 用戶端使用的本機服務介面。目前專業版 HTML 沒有呼叫它們；不要把它們描述成已整合在專業版頁面的即時檢索功能。API 也另外提供受保護的爬取與分類相關路由；正常開啟網頁不會送出爬取任務。

## 統計活頁簿

統計活頁簿檔案是 [`五檔案統計分析_20261128.xlsx`](../outputs/statistics-2026-11-28/五檔案統計分析_20261128.xlsx)。本機服務將該目錄掛載於 `/statistics/`，README 提供本機檔案連結。現行 `professional/index.html` 沒有直接連結這本活頁簿；頁面內的「匯出統計報表」程式會產生 CSV，不是 Excel。活頁簿是固定資料版本，CSV/API 有更新時不會自動重算。

## 執行環境

- 本機：使用根目錄啟動器或 `start-local.ps1`，需要 Python 環境、依賴套件、後端原始碼和本機資料根。
- GitHub Pages：只會提供已發布的靜態網頁與資料，不會執行 FastAPI 或本機 API。專業版 CSV 頁可用靜態檔案運作；R 碼 API 必須部署到可連線的服務後，才可另行由前端串接。
