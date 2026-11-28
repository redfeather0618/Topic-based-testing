# 評議梳｜金融消費評議研究後端

本專案提供爬蟲、文件查詢與不受理決定書R Code分類API。現行分類版本：`rcode-full-reasons-10`。

## 現在可以做什麼

| 功能 | 現行行為 |
|---|---|
| 爬蟲API | 選民國年度、西元日期區間及文件類型，背景下載並查詢進度 |
| 文件存放 | 評議決定書與不受理決定書依年度、類型、爭議類別分開保存 |
| 自動分類 | 只處理不受理決定書，從完整判斷理由收集本案適用的R01～R09多碼及原文依據 |
| 查詢API | 查詢分類結果、章節、來源記錄及分類版本歷史 |
| CSV輸出 | 爬蟲／上傳自動輸出，另提供唯讀篩選CSV下載；維持主表24欄，尚無.xlsx端點 |
| 人工標註統計 | 獨立唯讀快照API，需由維護者另行匯入授權資料；不與機器分類混算 |

爬蟲的`decision`指「評議決定書」，不代表每個請求均受理。自動R Code分類只處理`inadmissible`（不受理決定書）；選`all`會下載兩類，但只分類後者。

## 組員從哪裡開始

可直接轉傳給組員的版本：[組員交接訊息](docs/team-handoff-message.md)。已安裝組員請看第6節「六個唯讀API更新訊息」，依序git pull、重啟API，再以同一快照查詢／統計／下載CSV。

主要方式是[自行啟動API、選日期區間爬取](docs/team-handoff.md)，不需先取得PDF或資料庫。只有要沿用既有研究資料時才選用私人資料包；[資料包驗收](docs/team-handoff-acceptance.md)保留供參考，資料包不包含在repo。

1. **前端組員：讀[API串接教學](docs/frontend-contract.md)**，向維護者取得服務網址、權杖及允許的前端來源。
2. **部署維護者：讀[啟動與維運](docs/api-operations.md)**。`127.0.0.1`只供後端本機使用，其他電腦需用維護者提供的內網網址。
3. 欄位與完整介面見執行中服務的`/docs`、`/openapi.json`，以及[OpenAPI快照](docs/reference/openapi.json)。

## 本機啟動

在專案根目錄使用Python 3.12與PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api-dev.txt
# 本機開發權杖只存於目前程序環境；不要將值提交Git或貼到公開位置。
$env:FOI_API_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
# 指定維護者授權的資料根；不同電腦請填自己的絕對路徑。
$env:FOI_DATA_ROOT = 'C:\FOI-data'
New-Item -ItemType Directory -Force -Path "$env:FOI_DATA_ROOT\pdfs","$env:FOI_DATA_ROOT\metadata" | Out-Null
$env:FOI_ALLOWED_ORIGINS = 'http://localhost:5173,http://localhost:3000'
# 爬取前先確認來源使用條款與操作授權；啟動API本身不會自動爬取。
.\.venv\Scripts\python.exe -m foi_api --host 127.0.0.1 --port 8000
```

程式不自動載入`.env`；[.env.example](.env.example)是環境設定說明。來源PDF、人工工作簿、標註快照、權杖與本機分類結果不隨Git提供。全新部署可直接在/docs的POST /api/v1/crawl-jobs選年度、同年度起訖日期及文件類型。成功下載後自動存檔、索引，只對不受理文件分類並更新24欄主表／待確認CSV；詳見[交接流程](docs/team-handoff.md)。私人資料包改為選用；新資料根不會自動帶入維護者既有42份待確認，自爬結果也不能用來覆蓋或解除那些待確認。現行程式未讀取FOI_CRAWL_AUTHORIZED，不能用它作停用爬蟲的開關。

## 從爬取到下載主表

啟動後開啟 [本機 Swagger](http://127.0.0.1:8000/docs)，使用本機 API 權杖授權。

1. 用 `POST /api/v1/crawl-jobs` 選年度、起訖日期及文件類型，輪詢回傳的 `status_url`。已確認可使用來源時，可用民國 114 年、`2025-02-07` 單日做小批驗證。
2. 用 `GET /api/v1/rcode/results` 查詢分類，以 `GET /api/v1/rcode/review-queue` 查看待確認項目。結果內的 `pdf_url` 指向對應的原始 PDF。
3. 用 `GET /api/v1/rcode/exports/main.csv` 下載主表，或用 `GET /api/v1/rcode/exports/review.csv` 下載待確認清單。使用同一組篩選條件及列表回傳的 `snapshot_id`，即可匯出同一批結果。

同一份 PDF 首頁有多個案號時，API 用 `case_aliases` 回傳各自的 `案號-C1`，主表 CSV 每個案號各占一列。各案號用同一個 `document_id` 查原始 PDF、分類和細表。API 列表和統計以 PDF 版本計數，CSV 的 `X-Result-Count` 是匯出的列數。格式和篩選範例見 [API 串接教學](docs/frontend-contract.md)。

## 本機測試

安裝 `requirements-api-dev.txt` 後，可在乾淨 clone 使用合成資料執行測試。選用的真實 PDF 整合測試需將 `FOI_TEST_REAL_PDF` 指向民國 114 年評字第 5694 號的本機原檔。

```powershell
.\.venv\Scripts\python.exe -X utf8 -B -m pytest -q -p no:cacheprovider
```

首次從空資料根爬取的實測範圍見 [驗收摘要](docs/crawl-first-live-acceptance.md)。

## 系統與資料邊界

- 分類案號以PDF首頁為主；與官方案號不同只保留提示，不更改檔名或原檔。
- 同一 PDF 的各案號列是機器標註草稿，正式 Case 映射由人工流程管理。
- 不確定語氣、適用範圍、原文款次矛盾或資料不足保留`needs_review`；不代簽人工檢核。
- 九碼主表Screening不等於九碼細表完成；細規未定版部分不擴充推論。
- API 提供主表和細表 CSV，另有 [本機 XLSX 匯出工具](docs/fine-workbook-export.md)。
- `screening/`保留既有五碼事實規則／回放套件，與目前PDF九碼分類分開，不需安裝它即可使用現行API。

## 文件與來源

[文件總覽](docs/documentation-index.md)｜[架構](docs/architecture.md)｜[爬蟲指南](docs/crawler.md)｜[資料入口](docs/workspace-data-entry.md)｜[人工統計API](docs/annotations-api.md)｜[來源與權利](docs/provenance.md)｜[變更紀錄](CHANGELOG.md)

說明及教學註解使用繁體中文，程式欄位、狀態與識別字保留原名。沒有替上游資料或程式新增授權。

原始PDF查詢、受理／不受理文件索引及跨電腦搬移方式，請參閱 [原始文件索引與跨電腦部署](docs/portable-documents.md)。

分類結果唯讀列表、篩選、統計、待確認清單與CSV下載：[前端接法](docs/readonly-results-api.md)。維護者本機服務已依授權重啟驗收，其他部署更新後需重啟載入，既有分類不重跑。

## 人工複核與修正

新增獨立複核帳本、修正版本、明確確認與撤銷，以及有效結果查詢／統計／24欄CSV。請看[人工複核API接法](docs/human-review-api.md)。預設不配置寫入者；原42份待確認及自動分類不因部署而改變。

## 九碼細表草稿

分類後依R01～R09各自排程細表流程；九碼皆拆為欄位任務，保留已通過部分，只重試失敗任務。既有人工資料不重做，R02／R06／R09沿用維護者核准的專案程序情境規則，Sheet尚未定版狀態不變。設定、四個API、各碼CSV與待確認邊界見[九碼細表接法](docs/detail-workflows.md)，任務明細及局部重試見[中文說明](docs/detail-task-workflow.md)。需準備授權規則快照及本機Ollama；不回寫Sheet或正式映射。

細表草稿管理、人工複核與有效CSV：見[中文串接說明](docs/detail-management-api.md)。

分類歸檔索引（不搬原PDF）：見[中文操作說明](docs/classification-archive.md)。

細表設定完成後，用 `GET /api/v1/details/documents/{document_id}` 查看工作進度，再用 `GET /api/v1/details/jobs/{job_id}/exports/{r_code}.csv` 下載指定代碼的細表。缺少授權快照時，主表仍可分類與匯出，細表會回報 `RULE_SOURCE_UNAVAILABLE`。
