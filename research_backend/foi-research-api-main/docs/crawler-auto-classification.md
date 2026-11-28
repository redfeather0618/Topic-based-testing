# 爬蟲下載與自動分類

現行分類版本`rcode-full-reasons-10`。前端透過`POST /api/v1/crawl-jobs`選年度、日期及`document_types`；`all`下載兩類、`decision`下載評議決定書、`inadmissible`下載不受理決定書。

## 文件分流

評議決定書（I03）下載到自己的類型目錄，分類回報`skipped/NOT_INADMISSIBLE`。不受理決定書（100）在下載完成、路徑位於資料根pdfs且原始bytes符合metadata SHA-256後，才進入分類。分類另檢查PDF標題；來源類型與PDF不一致時保留待確認。

PDF以`年度/文件類型/爭議類別`分開，詳見[資料入口](workspace-data-entry.md)。來源年度不當成案號年度。爬蟲會下載兩類，但自動分類永遠不把評議決定書當成不受理PDF處理。

## 任務與結果

`queued/running/succeeded/partial/failed/interrupted`是任務狀態。`progress.stage=classifying`表示正分類；完成後讀`classification.items`及其中的`result_url`。爬蟲succeeded不代表全部分類classified，仍可能needs_review或failed。

同bytes、同分類版本會重用；新的來源案號／記錄隨本次查詢處理。相同record_id下載到不同bytes保留不同文件ID與版本。missing-only不主動重新下載所有既有URL，不宣稱能偵測未下載的遠端檔案變動。

單份分類失敗不阻塞下一份；同內容needs_review重用後仍是待確認。metadata-only不分類。沒有自動輪詢排程；需建立任務才會連線。相同Idempotency-Key回傳同一任務；新補抓另建新鍵。

分類結果位於`api/rcode/<VERSION>/doc-<SHA256>.json`，章節位於`api/sections/<版本>/`，來源事件位於`api/rcode/events.sqlite3`。來源事件不是正式Case映射，歷史result_url可能指向舊分類版本。

完整接法見[前端教學](frontend-contract.md)，本機驗收及限制見[正常流程驗收](normal-flow-integration-20261116.md)。
