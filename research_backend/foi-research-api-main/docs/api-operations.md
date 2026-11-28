# 後端 API 啟動與維運

本版提供文件查詢、背景補抓、進度輪詢與不受理PDF的R01～R09文件層分類。程式已完成本機測試，尚未部署公網。標註統計已實作，資料匯入及 FOI_ANNOTATION_ROOT 設定見[統計 API 教學](annotations-api.md)。相似案件與對話端點尚未實作。所有指令在本repo根目錄執行。

組員主要使用方式是[自行啟動API、選時間區間爬取](team-handoff.md)。可從空資料根開始，自動下載、索引、不受理分類與累計CSV輸出；私人資料包僅在沿用既有研究資料時選用。

## 安裝與啟動

使用Python 3.12；前端JavaScript整合測試另需Node.js 20.3以上。

```powershell
# 建立專用環境並安裝API；只運行服務不需要規則引擎。
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt

# 在目前PowerShell程序產生開發權杖；請透過團隊私下管道提供組員。
# 重新產生權杖並重啟服務後，舊權杖失效。不要提交真實值。
$env:FOI_API_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"

# 填入實際資料根目錄；省略時使用父工作區的data/foi_ods；既有collection由registry/sources.json登錄。
# 若尚無metadata，查詢會回空清單，不會自動爬取。
$env:FOI_DATA_ROOT = 'C:\Projects\評議梳\data\foi_ods'
$env:FOI_ALLOWED_ORIGINS = 'http://localhost:5173,http://localhost:3000'
.\.venv\Scripts\python.exe -m foi_api --host 127.0.0.1 --port 8000
```

服務提供 `/health`（只確認存活）、`/docs`（互動文件）、`/openapi.json`。業務端點需帶 `Authorization: Bearer <權杖>`。在/docs按Authorize輸入權杖後可查詢；執行POST會真正開始爬取，請先核對日期。程式不會自動讀取.env檔，環境變數須設在啟動服務的程序。

FOI_DATA_ROOT可使用絕對路徑；相對值固定相對於本repo，與啟動工作目錄無關。資料根目錄必須可寫，因為服務會建立任務DB及鎖，即使只查文件也需要。API不接受請求自訂路徑。若只要保留原資料唯讀，不要把正式服務指向該目錄；本次既有資料驗證只直接使用唯讀索引。

## 提供同網路組員連線

改以 `--host 0.0.0.0` 啟動，提供組員本機實際內網IP與連接埠，例如 `http://192.168.1.20:8000`；IP只是格式示例。0.0.0.0是監聽位址，不能當作提供組員的網址。若網路或主機防火牆阻擋，需由維護者依環境開放該連接埠；本程式不會修改防火牆。

將組員前端頁面的完整來源加入FOI_ALLOWED_ORIGINS，例如 `http://192.168.1.21:5173`，以逗號分隔並重啟。來源不含路徑或結尾斜線；協定、主機、埠號均須一致。不可設定 `*`。CORS只管瀏覽器，所有業務請求仍需權杖。共用權杖是開發機制；正式公網登入、HTTPS及權限設計另案處理。

## 查詢與建立任務

以下在另一個PowerShell視窗執行，先將FOI_API_TOKEN設為服務正在使用的同一個值，不要重新產生。

```powershell
$baseUrl = 'http://127.0.0.1:8000'
$headers = @{ Authorization = "Bearer $env:FOI_API_TOKEN" }
Invoke-RestMethod "$baseUrl/api/v1/documents?roc_year=114&page=1&page_size=20" -Headers $headers
```

以下POST會真正連線官方來源，僅在確認選定範圍後執行；本文件不會代為執行。

```powershell
# 同一操作的網路重送，重用此鍵及完全相同參數。
$headers['Idempotency-Key'] = [guid]::NewGuid().ToString()
$body = @{ roc_year = 114; document_types = 'all'; start_date = '2025-02-07'; end_date = '2025-02-07' } | ConvertTo-Json
$job = Invoke-RestMethod "$baseUrl/api/v1/crawl-jobs" -Method Post -Headers $headers -ContentType 'application/json' -Body $body
# 保存job_id；202只代表已受理。
$job.job_id
Invoke-RestMethod "$baseUrl$($job.status_url)" -Headers $headers
```

詳細欄位、輪詢及JavaScript範例見[前端串接教學](frontend-contract.md)。爬取年份為民國100年至台北時區當年；日期須為指定民國年的西元日期，省略起訖日則為全年。僅支援人壽保險；固定補抓策略，重新查來源並補新增、缺少或無效PDF。

## 任務、重啟與資料保存

- `metadata/`及`pdfs/`保存爬蟲原始資料；`api/jobs.sqlite3`保存任務及冪等鍵；`locks/`保存作業系統鎖檔。
- 同一資料目錄只可開一個API程序及一個爬取工作者。請使用本文件啟動指令，不加多worker或reload；第二API程序會拒絕啟動。
- 同範圍尚在執行時重送會取得同一任務；不同範圍回409。相同冪等鍵與參數即使任務已結束，也回原任務；要再次補抓須使用新鍵。相同鍵搭配不同參數回409。
- 正常Ctrl+C關閉會等待目前爬取結束。強制中斷後，下次啟動把殘留queued/running改為interrupted，不會自動重跑。查完原因後再建立新補抓任務。
- 本版沒有取消任務、列出歷史任務或刪除API。前端保存job_id；停止輪詢不會取消後端工作。
- API與本repo的CLI共用crawl.lock；若CLI正在爬取，API任務會以failed／crawler_busy結束。不要刪鎖檔試圖解除占用，應先確認另一程序是否仍在工作。
- 備份需在服務與爬蟲停止後，一併備份metadata、PDF與SQLite；不要只搬DB而遺漏資料。現行目錄整理工具已共用資料根鎖；舊版未共用鎖的工具仍應停機操作，備份亦應先停機。

`succeeded`以validation.complete嚴格為true為準；`partial`代表不完整，不應在網頁顯示完全成功。若出現failed，保留job_id交維護者查伺服器日誌；回應不提供本機路徑與完整例外。metadata載入失敗時，已有索引會帶catalog_stale=true與warnings；首次載入失敗回503。/health正常不代表文件完整或官方網站可連線。

## 離線驗證

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-api-dev.txt
.\.venv\Scripts\python.exe -m pip install -e ./screening
# API測試包括本機HTTP與Node.js前端範例，使用假來源及暫存目錄。
.\.venv\Scripts\python.exe -m pytest tests screening/tests -o addopts= -q
node --check examples/crawler-client.mjs
```

測試不爬官方網站、不呼叫模型，也不驗證部署網路。已執行結果見[驗證紀錄](validation.md)。


## 現行九碼分類與資料交接

分類版本為`rcode-full-reasons-10`，不需Ollama、LLM金鑰或規則Excel。分類器從完整判斷理由與文內正式引用取得代碼，不自動完成人工簽核或Case映射。原有screening套件另行保留，不是現行API的必要依賴。

組員可在POST /api/v1/crawl-jobs選擇roc_year、同年度的start_date/end_date與document_types。all下載兩類並分目錄，decision只下載評議決定書且跳過分類，inadmissible只下載並分類不受理決定書。呼叫前須由操作人確認來源授權。現行程式未讀取FOI_CRAWL_AUTHORIZED，設為0或1都不是啟用／停用開關；不要以環境變數設定代替授權確認。

API環境最少需要requirements-api.txt；測試另安裝requirements-api-dev.txt。不要執行舊Agent文件中的模型或P0依賴安裝來啟動目前服務。

原始PDF、metadata、api/rcode分類快取及人工資料都不隨clone取得。前端使用維護者服務時不用取得這些本機檔案；自行部署則另外準備合法資料或上傳PDF。分類快取更新按VERSION另存；舊record事件連結保留舊版本，不把舊快取冒充新結果。

常駐服務更新程式後需重啟；GET /api/v1/rcode/results/{document_id}預設版本與OpenAPI中的version預設值應一致。/health僅表示服務存活，請另外查詢已知PDF結果以確認資料根及分類版本。

本機CLI批次輸出到尚不存在的新目錄：

```powershell
.\.venv\Scripts\python.exe -m foi_rcode C:\合法資料\案件.pdf --output output\本次分類
```

CLI輸出results.json、主表.csv、待確認.csv；不寫API分類快取。若需API查詢，改用POST /api/v1/rcode/classify或爬蟲流程。尚無.xlsx匯出API。

## 唯讀結果管理

更新程式並重啟後，可使用[六個唯讀API](readonly-results-api.md)。查詢及CSV下載不重跑分類、不修改來源，CSV按快照回傳，不等同更新原本的自動匯出檔。既有常駐服務需重啟才能載入新路由；2026-11-17已依使用者授權重啟維護者本機服務並完成六端點實測；其他部署仍須各自重啟及驗收。

## 人工複核與分類修正

新增十個獨立複核／有效結果端點，操作及權限設定見[人工複核API接法](human-review-api.md)。原六個唯讀API、原機器CSV及42份待確認維持原意；需要個人授權才能寫入，不會因升級而自動簽核。


2026-11-17人工複核收尾：維護者本機8000埠服務已重啟並以實際HTTP核對新端點、24欄CSV與原六個唯讀API；確認／撤銷只在另一個隔離服務的合成資料測試，測後關閉隔離服務。正式42份待確認保留，正式複核寫入仍預設停用。詳見[驗收紀錄收尾段落](human-review-api-acceptance.md)。

## 九碼細表草稿

新增分類後自動排程的R01～R09獨立細表流程，已有人工作業不重做。設定、四個API、各碼CSV與待確認邊界見[九碼細表接法](detail-workflows.md)。需準備授權規則快照及本機Ollama；不回寫Sheet或正式映射。

2026-11-17細表服務重啟驗收：8000埠已載入九碼細表四端點；五碼排程／查詢／CSV在隔離HTTP服務完成，19筆人工承接未呼叫模型，正式42份待確認未變。R04測例保留模型日期抽取待複核，服務通過不代表候選內容已人工定稿。詳見[細表驗收後續授權段落](detail-workflows-acceptance.md)。


2026-11-20細表管理重啟驗收：本機8000埠已載入新增管理端點，10份草稿查詢、篩選及CSV經126次正式唯讀HTTP請求通過。人工確認／撤銷只在隔離合成服務測試，測後關閉；兩項日期順位、正式42份待確認保留，未重跑模型。詳見[細表管理驗收](detail-management-acceptance.md)最後段落及[中文接法](detail-management-api.md)。
