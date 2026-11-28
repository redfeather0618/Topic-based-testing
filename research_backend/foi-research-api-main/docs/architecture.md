# 現行架構

```text
foi_ods_crawler.py    官方查詢、年度／日期分段、下載及完整性檢查
foi_ods_scope.py      來源範圍、既有檔案與補抓策略
foi_crawl_lock.py     API／CLI共用寫入鎖
foi_storage/         共用資料根、來源登錄、歷史metadata及安全複製工具
foi_api/             文件查詢、背景任務、認證、人工快照統計
foi_rcode/           PDF解析、章節、九碼分類、保存與分類查詢API
tests/               目前API、爬蟲、分類與儲存回歸
screening/           保留既有五碼事實規則及離線回放，獨立於PDF分類
```

## 兩條明確分工

爬蟲任務選擇年度、日期與`document_types`，下載評議決定書及／或不受理決定書。兩類PDF各自進入`pdfs/roc年度/文件類型/爭議類別/`。爬蟲不以分類結果更改來源類型或搬動舊文件。

下載完成且來源路徑、SHA-256符合記錄的不受理PDF，送入同一個`classify_and_store`入口：嚴格解析PDF→章節切分→完整判斷理由分類→保存→API回傳。評議決定書以來源類型I03跳過分類；100才允許進入不受理流程，另核對PDF標題。`POST /api/v1/rcode/classify`也使用此入口。

人工標註快照是另一條唯讀查詢路徑；分類輸出不回寫快照、Sheet或正式映射，也不冒用人工檢核者。

## 識別與版本

- 官方`record_id`用於目錄與來源事件，不是文件雜湊ID或人工Case ID。
- `document_id=doc-<完整PDF SHA-256>`；不同bytes為不同版本，案號相同也不合併。
- 分析案號來自PDF首頁，多個案號保留陣列；不建立正式Case對照。
- 同份PDF及同分類VERSION重用快取；更新分類演算法須升版，不覆寫舊版本。
- 原文證據保留頁碼、起迄字元與逐字引用；不以正規化文字hash取代原PDF雜湊。

## 任務與服務

API持有單一資料根的`api-service.lock`，爬蟲任務與CLI共用`crawl.lock`。SQLite保存任務及冪等鍵；啟動只將未完成任務標示interrupted，不自動補抓。每次下載後觸發本次記錄的分類，不是輪詢網站排程器。JSON分類快取、章節與來源事件分開保存，原始資料不隨Git提供。
