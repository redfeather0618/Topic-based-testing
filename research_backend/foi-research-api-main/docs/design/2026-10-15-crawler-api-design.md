# 爬蟲 API 第一版設計

設計日期：2026-10-15；實作更新：2026-10-16。爬蟲端點已實作，操作契約見[中文串接教學](../frontend-contract.md)與[OpenAPI](../reference/openapi.json)。服務尚未部署公網。

## 目的與範圍

2026-10-16範圍確認：先交付爬蟲API；唯讀標註統計API保留後續規劃，僅處理R03/R04/R05/R07/R08；R01/R02/R06/R09先不做。其計數契約與相似案件／chatbot後續規劃見 [標註API補充規格](2026-10-15-annotation-api-roadmap.md)。兩模組共用HTTP服務，爬蟲文件與人工Case保持不同識別，不直接混算。

提供前端組員可串接的案件查詢、建立爬取任務與進度查詢功能。沿用現有 FOI ODS 人壽保險爬蟲與既有資料；第一版以文件為一筆資料，record_id不是人工標註的Case ID。一份決定書拆分多個Case的能力不包含於此API。

不加入五碼判定、PDF文字抽取、排程、自動雲端上傳或前端頁面。第一版提供官方PDF連結，不提供本機檔案下載。

## 方案選擇

1. **推薦：FastAPI＋單一背景工作者＋本機SQLite任務紀錄。** 前端立即收到任務ID；任務狀態可留存，沿用JSON資料集，不遷移原始文件資料。
2. 同步HTTP直接執行爬蟲：元件少，但長時間請求容易逾時，前端難以呈現進度。
3. Redis/Celery等外部任務佇列：適合多機與大量並行；目前單機爬取沒有這項需求，增加部署成本。

選用方案1。FastAPI負責輸入驗證、JSON介面及OpenAPI文件；應用層自己管理任務生命週期，不能把HTTP回應完成當成爬取完成。

## 程式與資料邊界

- API位於爬蟲專案 本 repo 根目錄，新增 foi_api/ 模組及獨立API依賴清單。
- 重用 foi_ods_crawler.py、foi_ods_scope.py。加入可選進度回呼與共用寫入鎖，保留原CLI行為與測試。
- 不將API塞入 screening 子目錄；該目錄是保留來源歸屬的引擎匯入副本，沒有巢狀Git版本庫。
- 原metadata及PDF保持現有格式與目錄；SQLite僅保存任務、參數、狀態及冪等鍵。
- API的讀取模型隱藏本機路徑、完整例外與內部checkpoint；錯誤細節留伺服器日誌。
- 同一資料目錄僅容許一個爬取寫入者；API與CLI使用同一作業系統檔案鎖。API第一版只支援單一server worker。

## HTTP介面

所有業務路徑前綴 /api/v1；JSON為UTF-8。

| 方法與路徑 | 契約 |
|---|---|
| GET /health | 回應服務可用；不連官方網站，不宣稱資料完整 |
| GET /api/v1/documents | 分頁與篩選，回items、total、page、page_size、catalog_updated_at |
| GET /api/v1/documents/{id} | 回單一文件；不存在404 |
| POST /api/v1/crawl-jobs | 建立任務，回202、job_id、status、status_url及Location |
| GET /api/v1/crawl-jobs/{id} | 查任務狀態、階段、計數、驗證摘要與錯誤代碼 |
| GET /docs、GET /openapi.json | 互動文件與機器可讀規格 |

查詢參數：roc_year、document_type（decision或inadmissible）、case_number（子字串）、dispute_category（完整標籤）、page（預設1）、page_size（預設20、最大100）。排序固定為決定日期降冪、id升冪；日期無法解析者置後。翻頁期間資料更新可造成順序變動，前端可用catalog_updated_at辨識。

文件回應欄位：id、case_number、roc_year（蒐集的決定年度，不從案號推定）、document_type、document_type_label、decision_date（ISO或null）、decision_date_raw、dispute_category、source_pdf_url、crawled_at、pdf_download_status、collection_complete。保留原始日期供核對，不自造摘要。

多份metadata的record_id去重，優先採有效爬取時間較新的一筆；同時刻以來源檔名固定排序。collection_complete來自該來源metadata的validation.complete，與文件下載狀態分開。索引包含可解析的部分蒐集資料，不把它們標成完整。

建立任務範例：

```json
{"roc_year":115,"document_types":"all"}
```

roc_year必填，允許民國100年至伺服器當前年；document_types允許all、decision、inadmissible，預設all。可選start_date/end_date使用西元ISO日期，必須同時提供、在該民國年內且起日不晚於迄日；省略則該年全年。

第一版固定missing-only、下載PDF、沿用0.5秒最小間隔與既有重試策略；不接受任意網址、輸出路徑、覆寫及刪除參數。

可帶Idempotency-Key（1至128字元）：同key同參數回原任務，不重啟；同key不同參數回409。未提供key時，與活躍任務範圍完全相同則回該任務；不同範圍遇忙碌回409及active_job_id。第一版不累積等待佇列。

## 任務生命週期與進度

狀態：queued → running → succeeded / partial / failed；服務中斷後，未終結任務標interrupted。queued只表示已落盤、尚未由單一工作者接手。

階段：preflight、querying、downloading、validating、finished。計數提供query_batches_completed、records_discovered、downloads_processed、downloads_total、download_failures。查詢尚未完成時總量未知，相關總量回null，不提供虛構整體百分比。

回應包含created_at、started_at、updated_at、finished_at（UTC ISO）、request、progress、validation、error。validation僅在產生結果後出現，含complete、scope_status、unique_record_count、metadata_error_count、pdf_error_count。

- succeeded：crawl返回且validation.complete嚴格為true。
- partial：crawl返回但完整性驗證未通過。
- failed：執行例外或無法取得可驗證結果。
- interrupted：服務重啟時發現上次未完成的任務；不自動重新連線爬取。前端可明確新建任務補抓。

任務先持久化再回202；worker失敗需寫入終結狀態並釋放鎖。任務紀錄不能只有記憶體。正常關閉等待正在執行的爬取；強制中斷留待下次啟動標interrupted。保留原爬蟲checkpoint及PDF驗證能力。

## 讀取一致性與錯誤

啟動時讀取現有正式metadata，排除checkpoint、validation、registry、organization檔。以檔案mtime與大小偵測變更；重建索引後原子替換，讀取不看半套新索引。

metadata損壞不可靜默略過而回完整清單：初次載入失敗時文件端點回503 catalog_unavailable；已有索引時保留舊索引並回catalog_stale=true及不含本機路徑的警告。任務查詢仍可使用。

統一錯誤格式：{"error":{"code":"...","message":"...","details":{}}}。400保留給格式錯誤，422為欄位驗證，401為缺少或錯誤token，404找不到，409忙碌或冪等鍵衝突，503服務／索引不可用。例外不直接回傳repr或檔案路徑。

## 組員連線與交付

初始交付採本機／同網路開發服務；預設綁127.0.0.1，不自動建立公網入口。啟動腳本支援明確指定host；組員跨機使用需可連到該主機，此版沒有雲端部署完成的宣稱。

業務API要求環境變數設定的Bearer token；缺token設定時啟動失敗。組員開發時自行輸入token，不將token寫入範例或前端原始碼。正式公開前端登入與多使用者權限另案設計。

CORS以環境變數列出允許的前端origin，預設localhost:3000與localhost:5173；支援Authorization與Idempotency-Key預檢，不使用任意來源通配。交付啟動說明、環境範例、OpenAPI與JavaScript建立任務／輪詢／查詢範例，輪詢建議每2秒，終結狀態停止。

## 驗收

1. 原爬蟲離線測試繼續通過，原資料不變。
2. 使用暫存資料驗證篩選、分頁、穩定排序、去重、找不到及錯誤metadata處理。
3. 假爬蟲測試202即時返回、進度更新、成功／部分／失敗、冪等重送、忙碌、重啟後interrupted及鎖釋放。
4. 驗證驗證失敗不能標成功、未知總量不冒稱100%。
5. 驗證日期邊界、輸入限制、token、CORS預檢、路徑不外洩及OpenAPI範例。
6. 真實既有metadata唯讀查詢煙霧測試；不因測試自動重新爬取全年資料。
7. 前端範例可用測試任務完成建立→輪詢→讀取結果，明確標記模擬測試和官方網站實際爬取的差別。

## 依據

現有程式：foi_ods_crawler.py 的 crawl、parse_records、download_all_pdfs、parse_args；foi_ods_scope.py 的 collection_metadata_files。

FastAPI官方文件：[背景工作](https://fastapi.tiangolo.com/tutorial/background-tasks/)、[CORS](https://fastapi.tiangolo.com/tutorial/cors/)。本設計的持久化、單寫入者與重啟恢復是應用層責任。

本設計最初在原爬蟲工作區撰寫；接管後收錄於新的foi-research-api版本庫，原來源版本庫保持不變。
