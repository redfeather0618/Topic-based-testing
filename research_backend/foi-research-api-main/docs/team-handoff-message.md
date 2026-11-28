# 組員交接訊息（可直接轉傳）

大家好，請以「自己啟動API、選時間區間爬取」作為主要使用方式，**不用先拿私人資料包**。

Repo（需有私有專案權限）：

https://github.com/CCCChrissss/foi-research-api

本次教學採用已實測成功的單日範例：**民國114年、2025-02-07**。實測82份PDF中，72份評議決定書只存檔與索引，10份不受理自動分類；主表10列、本批待確認0列。既有42份待確認另行保留。詳見[驗收摘要](crawl-first-live-acceptance.md)，日後官方筆數可能變動。

## 1. 安裝並啟動自己的API

使用Python 3.12與PowerShell 7，在repo根目錄操作：

```powershell
git clone https://github.com/CCCChrissss/foi-research-api.git
cd foi-research-api
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api-dev.txt

# 使用自己的資料目錄，無須先放入PDF或資料庫。
$env:FOI_DATA_ROOT = 'D:\FOI\crawler-data'
New-Item -ItemType Directory -Force -Path "$env:FOI_DATA_ROOT\pdfs","$env:FOI_DATA_ROOT\metadata" | Out-Null
$secret = Read-Host '輸入自己保存的API權杖，不含空白' -AsSecureString
$env:FOI_API_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
$secret = $null
$env:FOI_ALLOWED_ORIGINS = 'http://localhost:5173,http://localhost:3000'
.\.venv\Scripts\python.exe -m foi_api --host 127.0.0.1 --port 8000
```

先自行產生並保存權杖，建議至少32字元；API與前端使用同一把，不提交Git。服務佔用此視窗，Ctrl+C停止。不需Ollama、LLM或Google權杖；程式不自動載入.env。

## 2. 選日期區間建立爬蟲任務

先確認來源使用條款及取得爬取授權，再操作。現行程式未讀取 `FOI_CRAWL_AUTHORIZED`，設定0不會停用爬蟲，不能把它當成權限開關。

開啟 `http://127.0.0.1:8000/docs`，按Authorize輸入同一權杖，不加Bearer前綴。執行 `POST /api/v1/crawl-jobs`，範例：

```json
{
  "roc_year": 114,
  "document_types": "all",
  "start_date": "2025-02-07",
  "end_date": "2025-02-07"
}
```

起訖日期是西元日期，必須同屬指定民國年度；跨年度請拆成不同任務。先選小區間驗證；範例區間可能沒有資料。document_types可選：

- `all`：下載評議決定書與不受理決定書，分開保存。
- `decision`：只下載評議決定書，不做R Code分類。
- `inadmissible`：只下載不受理決定書並自動分類。

202只表示任務建立，請保存job_id，依回傳status_url輪詢。任務終態有succeeded、partial、failed、interrupted。succeeded不表示所有分類都已確認，仍須檢查classification的failed、needs_review及items；不代表人工已檢核。

## 3. 自動存檔、分類及CSV

流程：**爬蟲下載PDF → 分類型存檔 → SHA-256與文件索引 → 不受理文件章節解析及R Code分類 → 儲存JSON → 更新累計CSV → API查詢**。

以自己的FOI_DATA_ROOT為基準：

```text
pdfs/roc114/評議決定書/<爭議類別>/<檔名>.pdf
pdfs/roc114/不受理決定書/<爭議類別>/<檔名>.pdf
metadata/                                      爬蟲來源紀錄
api/documents.sqlite3                          兩類PDF的位置索引
api/rcode/rcode-full-reasons-10/doc-<SHA>.json   不受理分類結果
api/rcode/rcode-full-reasons-10/csv/主表.csv
api/rcode/rcode-full-reasons-10/csv/待確認.csv
```

不用另外手動執行分類或匯出。CSV是同一資料根與分類版本的累計結果，24欄與人工主表一致；不是只有這次日期區間，也不是人工完成資料。評議決定書不加入不受理主表；全新資料根若只抓評議決定書，CSV可能只有表頭。來源缺失或原文矛盾保留待確認，不強判。

## 4. 前端API接法

API網址：`http://127.0.0.1:8000`。業務請求帶 `Authorization: Bearer <自己的權杖>`。

| 功能 | 方法與路徑 |
|---|---|
| 健康檢查 | `GET /healthz` |
| 建立爬蟲任務 | `POST /api/v1/crawl-jobs` |
| 查任務進度 | `GET /api/v1/crawl-jobs/{job_id}` |
| 官方文件清單 | `GET /api/v1/documents` |
| 分類結果 | `GET /api/v1/rcode/results/{document_id}` |
| 原檔資訊 | `GET /api/v1/rcode/documents/{document_id}` |
| PDF預覽／下載 | `GET /api/v1/rcode/documents/{document_id}/pdf`，下載加 `?download=true` |

任務完成後，從 `classification.document_index` 取兩類原檔的document_id；不受理分類的result_url在 `classification.items`。API文件ID是 `doc-<完整SHA-256>`，不是官方record_id，也不是CSV的年度案號。PDF需以帶權杖的fetch取得Blob再預覽或下載。

CSV仍自動保存在後端，也新增[唯讀查詢、篩選、統計與CSV下載API](readonly-results-api.md)。主表下載為GET /api/v1/rcode/exports/main.csv，待確認為GET /api/v1/rcode/exports/review.csv；使用與列表相同的snapshot_id及篩選。沒有.xlsx端點，勿把PDF下載API當成CSV下載API。

## 5. 私人資料包改為選用

只有要沿用維護者已整理的歷史PDF、分類與CSV時，才向Chris取得 `foi-data-20261117.zip` 及SHA-256校驗檔。自己爬取不保證重現相同PDF版本或相同待確認清單；資料包的校驗與啟動方式見[完整交接教學](team-handoff.md)。

**既有42份待確認繼續保留，不要改成已確認、代簽或覆蓋人工標註。** 全新自爬資料根的待確認數依實際結果而定，不必湊成42。建議使用不同資料根保存自爬資料與歷史快照。

資料包、PDF、資料庫、分類結果、人工資料與真實權杖都不要上傳GitHub。每台電腦的localhost指自己；若共用後端請改用該主機實際網址並設定CORS。

完整操作與錯誤排除：[組員本機啟動、爬取與選用資料包](team-handoff.md)。

## 6. 六個唯讀API更新訊息（可直接轉傳）

大家好，後端已更新六個唯讀API，請先更新程式並重啟自己的服務：

```powershell
git pull --ff-only origin main
# 停止舊API後，在已設定資料根目錄與權杖的視窗重新啟動：
.\.venv\Scripts\python.exe -m foi_api --host 127.0.0.1 --port 8000
```

若重開PowerShell，需重新設定FOI_DATA_ROOT、FOI_API_TOKEN與FOI_ALLOWED_ORIGINS；程式不自動載入.env。**不用重新爬取或分類既有資料。**

API網址：`http://127.0.0.1:8000`；互動文件：`http://127.0.0.1:8000/docs`。以下端點都要帶：

```http
Authorization: Bearer <自己的API權杖>
```

| 功能 | GET路徑 |
|---|---|
| 分頁分類列表 | /api/v1/rcode/results |
| 篩選結果統計 | /api/v1/rcode/summary |
| 篩選選項及數量 | /api/v1/rcode/filter-options |
| 待確認清單 | /api/v1/rcode/review-queue |
| 主表CSV下載 | /api/v1/rcode/exports/main.csv |
| 待確認CSV下載 | /api/v1/rcode/exports/review.csv |

**先查列表，取得snapshot_id，再把同一個ID與篩選條件帶給統計及CSV。** 這樣爬蟲同時新增資料時，畫面與下載筆數才會一致。

例如查詢明確含R03的待確認文件：

```text
/api/v1/rcode/results?status=needs_review&r_code=R03&page=1&page_size=20
```

取得回應中的snapshot_id後（將下面的ID替換成實際值）：

```text
/api/v1/rcode/summary?snapshot_id=<ID>&status=needs_review&r_code=R03
/api/v1/rcode/exports/review.csv?snapshot_id=<ID>&r_code=R03
```

支援案號、PDF案號年度、官方決定日期、爭議類型、分類狀態、版本及R Code篩選。多碼可重複傳，例如：

```text
r_code=R03&r_code=R08&code_match=all
```

any表示符合任一碼，all表示全部符合；uncertain_code查原本明列的疑義碼，不等於確認YES。review-queue及review.csv固定needs_review，不另傳classified。

注意：

- 只有列表與待確認列表接受page、page_size；統計及CSV不帶頁碼，下載完整篩選集合。
- CSV維持主表24欄、UTF-8 BOM，以帶權杖的fetch取得Blob後下載，範例見[完整接法](readonly-results-api.md)。
- 快照過期、被淘汰或服務重啟後可能回409 snapshot_expired，請重新查列表取得新快照，不只把CSV換成最新資料。
- 計數單位是PDF版本，不是正式Case數；多碼統計合計可能超過文件總數。
- **既有42份待確認先保留，不代簽、不改成人工完成，也不要覆蓋人工標註。** 各自新爬資料根的待確認數可能不同，不必湊成42。
- 這六個端點不會重跑分類或改寫Sheet／正式映射；測試資料、PDF、資料庫、分類結果、人工資料與權杖都不要提交Git。
- localhost指自己的電腦；共用後端請改用該主機實際網址並依維護者設定CORS。

完整參數與前端範例：https://github.com/CCCChrissss/foi-research-api/blob/main/docs/readonly-results-api.md
