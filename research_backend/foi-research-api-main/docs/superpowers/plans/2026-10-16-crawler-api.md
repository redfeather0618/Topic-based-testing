# 爬蟲 API 實作計畫

> 給執行者：使用 superpowers:executing-plans 逐項實作；若使用者選擇分工，再使用 superpowers:subagent-driven-development。核對下列清單並記錄實際測試結果。

**目標：** 讓前端組員能透過API操作資料擴充：查文件、選期間啟動補抓、查進度與完整性結果。

**架構：** FastAPI提供HTTP介面，單一背景工作者呼叫既有爬蟲。SQLite保存任務及冪等鍵；JSON/PDF沿用既有資料結構。API與CLI共用跨程序寫入鎖，文件查詢使用可替換的唯讀索引。

**技術：** Python 3.12、FastAPI、Uvicorn、SQLite、既有requests與BeautifulSoup；跨平台檔案鎖採portalocker，版本於實作時核對並鎖定。測試使用pytest與HTTP測試客戶端。

**設計依據：** [爬蟲API設計](../../design/2026-10-15-crawler-api-design.md)。本計畫僅實作爬蟲部分，不含標註統計或前端畫面。

## 全域限制

- API位於foi_api/，不更改screening引擎。
- 第一版只支援人壽保險、指定民國年度及同年日期範圍；document_types為all/decision/inadmissible。
- 固定missing-only、下載PDF、最小間隔0.5秒；不接受任意網址、路徑、覆寫或刪除。
- 單一服務程序、單一爬取工作者；不同活躍範圍回409，不累積等待佇列。
- 任務以validation.complete嚴格為true才成功；未知進度總量為null。
- 原資料不提交Git；測試以假來源與暫存目錄執行，不自動發起全年真實爬取。
- 中文文件與註解；欄位及路徑保留英文。預設僅綁127.0.0.1。

## 覆核焦點

1. 同時點擊與重送不能產生兩個寫入者：任務2以並發提交及跨程序鎖測試。
2. 重啟不能把執行中當成功，也不能誤中斷另一個仍存活的服務：任務2以服務單例鎖及恢復測試。
3. 部分下載失敗不能顯示完整成功：任務3以部分結果與例外測試。
4. 索引更新中遇損壞檔案不能回空清單冒充完整資料：任務1測試初始503及舊索引保留。
5. 相對路徑與日期邊界不能依啟動目錄悄悄改變：任務3、4測試絕對資料根目錄、跨年與閏日。

## 任務1：可查詢的文件索引

檔案：新增foi_api/catalog.py、foi_api/models.py、tests/api/test_catalog.py。

介面：Catalog(metadata_dir: Path)，refresh()、list_documents(filters: DocumentFilters) -> DocumentPage、get_document(record_id: str) -> DocumentView。輸出欄位與篩選依設計，不外露本機路徑。

- [x] 先寫失敗測試：同record_id選較新有效crawled_at，同時刻以檔名升冪第一筆決定；日期降冪／id升冪、未知日期最後；頁碼1起、每頁最大100。
- [x] 測試忽略checkpoint/validation/registry/organization；初始損壞metadata回catalog_unavailable，已有索引時保留舊資料並標stale；metadata目錄無資料時回合法空清單。
- [x] 執行 `python -m pytest tests/api/test_catalog.py -q`，確認先因缺功能失敗。
- [x] 實作嚴格讀取、mtime/size簽章、快照式索引替換、篩選、去重與分頁；錯誤不暴露路徑。
- [x] 重跑上述測試通過，提交此項變更。

## 任務2：任務持久化與執行互斥

檔案：新增foi_api/job_store.py、foi_api/jobs.py、foi_crawl_lock.py、tests/api/test_jobs.py、tests/api/test_lock.py。

介面：JobStore(db_path: Path).create_or_reuse(request: CrawlRequest, key: str | None) -> tuple[JobView, bool]；get(job_id: str) -> JobView；JobManager.submit(request, key) -> JobView；worker接受runner(request, progress_callback) -> dict。CrawlerLock(data_root: Path)為非阻塞context manager。

- [x] 先寫失敗測試：同key同參數回同id，不同參數409；無key同活躍範圍回同id，不同範圍409；兩個同時提交只有一個新任務。
- [x] 測試queued/running重啟成interrupted且不執行爬取；第二服務實例無法取得單例鎖時拒絕啟動，不改第一服務DB狀態；跨程序爬取鎖被占用時不寫資料。
- [x] 執行 `python -m pytest tests/api/test_jobs.py tests/api/test_lock.py -q` 確認失敗。
- [x] 使用SQLite交易保存任務與冪等鍵，序列化提交；先記錄再交工作者。鎖和資料根目錄使用解析後絕對路徑。服務單例鎖與每次爬取寫入鎖分開。
- [x] 實作worker終結狀態及例外清理；正常關閉等待工作者。重跑通過並提交。

## 任務3：既有爬蟲的進度與任務介接

檔案：修改foi_ods_crawler.py；新增foi_api/runner.py、tests/api/test_runner.py；擴充tests/test_foi_ods_crawler.py。

介面：crawl(args, *, progress_callback=None) -> dict，回呼接受完整進度快照dict；run_crawl(request: CrawlRequest, data_root: Path, progress_callback) -> dict。原CLI仍能呼叫crawl(args)。

- [x] 先寫失敗測試：查詢階段downloads_total為None，下載階段逐筆更新processed/failures，驗證階段存在；complete=false為partial，例外為failed，不能只看程式返回。
- [x] 測試在不同cwd下使用同一絕對data_root取得相同輸出路徑；與CLI並行時共用寫入鎖；鎖在成功與失敗後都釋放。
- [x] 執行 `python -m pytest tests/api/test_runner.py tests/test_foi_ods_crawler.py -q` 確認新增測試失敗。
- [x] 在既有查詢／下載／驗證節點加入可選回呼，保留原結果格式、重試與限速；crawl入口取得共用鎖，API不得再巢狀取得同一鎖。
- [x] adapter用既有parse_args產生合法參數，固定missing-only；所有路徑由data_root產生，不接收使用者路徑。
- [x] 執行上述測試與 `python -m unittest discover -s tests -v`，通過後提交。

## 任務4：HTTP端點、設定與啟動

檔案：新增foi_api/app.py、foi_api/config.py、foi_api/__main__.py、requirements-api.txt、requirements-api-dev.txt、tests/api/test_http.py。

介面：create_app(settings: Settings, runner=run_crawl) -> FastAPI；Settings包含data_root、token、allowed_origins。CLI `python -m foi_api --host 127.0.0.1 --port 8000` 啟動單worker、不開reload。

- [x] 先寫失敗測試：四個業務端點、health、OpenAPI；POST立刻202與Location、job_id；假runner用事件阻塞，證明HTTP不等待下載。
- [x] 測試token缺設定啟動失敗、錯誤token401、精確來源CORS預檢；404、409、422、503及非預期例外的統一中文錯誤格式。
- [x] 測試年度100至台北時區當年，日期須成對、同年且順序合法，包含閏日；額外網址／路徑欄位422；page_size超過100回422；冪等鍵1至128字元。
- [x] 執行 `python -m pytest tests/api/test_http.py -q` 確認失敗。
- [x] 實作路由與輸入／輸出模型，健康檢查不連來源；公開health/docs/openapi，業務路由要求Bearer token。CORS允許Authorization、Idempotency-Key，暴露Location。
- [x] 實作啟動／關閉生命週期、環境設定FOI_API_TOKEN、FOI_DATA_ROOT、FOI_ALLOWED_ORIGINS；缺少token時不產生預設密鑰。保留內部錯誤日誌，回應不含token或本機路徑。
- [x] 測試通過並提交；依賴版本在獨立環境安裝，不改原工作區虛擬環境。

## 任務5：組員交付與整合驗收

檔案：更新README.md、docs/frontend-contract.md、docs/crawler.md、docs/architecture.md、docs/handover.md、docs/validation.md、docs/documentation-index.md；新增docs/api-operations.md、examples/crawler-client.mjs、tests/api/test_workflow.py。

- [x] 先寫流程測試：假來源建立任務→輪詢終結→查文件；部分／失敗分支，測試不得存取官方網路。
- [x] 執行 `python -m pytest tests/api/test_workflow.py -q`，以未完成流程失敗為基準，完成整合後重跑。
- [x] 提供中文啟動、環境、同網路連線、資料根目錄、token與CORS設定；前端範例接收外部網址/token，不包含真實憑證。
- [x] 文件只將已交付的爬蟲端點改標已實作；統計、相似查詢、chatbot仍標規劃。API實作不等於公網部署。
- [x] 執行 `python -m pytest tests/api -q`、既有22項爬蟲測試、294項規則回歸及 `git diff --check`；以實際新結果記錄，不預填PASS。
- [x] 既有metadata唯讀煙霧測試核對API筆數與去重結果，不改來源；在暫存目錄與loopback服務做真實HTTP假來源驗收，明標非官方爬取驗證。
- [x] 檢查中文文件連結、JavaScript語法、OpenAPI與範例一致性；確認Git無資料、token、DB或PDF，再提交並推送新repo。

## 執行選項與當前狀態

使用者已授權本任務直接實作；任務1至5已完成實作與交付核對；合計356項測試通過，最終獨立覆核無未解事項。Git發佈結果以遠端main提交為準。由同一實作者完成程式，另行獨立唯讀覆核。所有測試使用假來源，不自動啟動正式全年爬取。

實作裁定：runner實際介面為(request, data_root, progress_callback)。換工作目錄的回歸驗證發現舊PDF相對前綴問題，已將已知data/foi_ods/pdfs依metadata位置重定位，保留其他路徑規則。覆核指出500錯誤缺CORS，已用失敗測試確認後補修；正式來源及公網部署不列入離線驗收。Windows執行紀錄使用本機Markdown取代shell輔助腳本。
