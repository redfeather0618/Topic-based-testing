# 可攜式原始文件索引驗收（2026-11-17）

本次完成原檔位置索引、上傳封存、受理及不受理文件的原檔 API，以及搬移與重建驗收。沒有重跑已完成分類、修改 Sheet、人工資料或正式映射，本報告記錄提交前驗收；後續發布以 Git 紀錄為準。驗收時 Git 基準為 `aa11d1a3efb73a48216e98eb344f76d89c062a31`。

## 交付與變更

| 檔案 | 內容 |
|---|---|
| `foi_storage/documents.py` | SQLite 相對路徑索引、雜湊驗證、重建、受控副本封存及明確來源匯入 CLI |
| `foi_rcode/integration.py` | 爬蟲兩類文件均索引；分類仍只處理不受理，上傳沿用快取並封存原始 bytes |
| `foi_rcode/routes.py` | 原檔可用性及分類版本查詢、授權 PDF inline／attachment 回傳 |
| `foi_api/app.py` | CORS 開放讀取 Content-Disposition 與 ETag 回應標頭 |
| `tests/rcode/test_document_store.py` | 11 項新增回歸：搬移、重建、雙類型、來源匯入、缺檔、竄改、權限及快取保留 |
| `scripts/verify_portable_documents.py` | 三類真實樣本隔離搬移／重建及 API 原始 bytes 驗收 |
| `docs/portable-documents.md` | 中文 API 接法、換電腦操作、歷史副本匯入與限制 |
| `README.md`、`docs/frontend-contract.md`、`docs/reference/openapi.json` | 入口及 OpenAPI 更新 |

## 資料與原檔保全

- 初始資料根內 4,407 個 PDF 版本全數建好索引，無錯誤。
- 另建立 1,762 個歷史原檔副本至 `pdfs/imports/<SHA-256>.pdf`；歷史原位置全部保留。沒有以案號或檔名模糊配對。
- 最終 `api/documents.sqlite3` 收錄 **6,169 個唯一 PDF 版本／6,169 個位置**，涵蓋既有歷史原檔清單的所有唯一 bytes，索引錯誤為零。
- **3,173 個既有分類版本全部有對應原檔**，缺檔數零。
- 對照既有歷史清單，**7,337 份實體原始 PDF 副本的雜湊全部相符**。
- 初始索引前後核對 **28,769 份既有 JSON** 雜湊不變；歷史副本匯入時另核對 **3,182 份分類／人工註記 JSON** 不變。
- 分類狀態仍為 **3,129 classified、42 needs_review、2 out_of_scope**；原有矛盾維持待確認，不代簽。

## 可執行驗收結果

1. `python -X utf8 -B -m pytest -q -p no:cacheprovider`：**246 passed**。
2. `python -X utf8 -B -m pytest screening/tests -o addopts= -q -p no:cacheprovider`：**297 passed**。
3. 真實樣本三份：不受理、受理、歷史匯入各一份。搬移到另一個資料根後，分別用舊資料庫及刪除後重建的資料庫驗證 API，**6 次原檔回傳 SHA 全部通過**，預覽及下載 bytes 均與原件相同。
4. 重啟既有本機 `127.0.0.1:8000` 服務前，確認無 queued／running 工作且監聽程序身分正確。沿用既有本機 DPAPI 權杖，沒有輸出或變更權杖。新版服務實際 HTTP 查詢及下載三份原檔，**3／3 通過**。
5. 未授權 401、無原檔 404、來源 bytes 不符 409；同 SHA 多位置可讀相符副本；同案號不同 bytes 保留為不同文件。來源與目標匯入目錄重疊會拒絕。
6. 獨立唯讀程式審查未發現阻擋缺陷；來源與目標目錄重疊防護建議已補測並修正。

驗收紀錄存於本機忽略目錄 `deliverables/portable-documents-20261117/`，包含 verification.json、live-api.json、import-verification.json 與 preservation.json。實際原檔、SQLite、分類輸出與憑證不應上傳 Git。

## 部署範圍與限制

原檔 API 與新 SQLite 只依目前資料根及相對路徑工作；搬移時必須一起攜帶 PDF、分類與章節快取。只有 SQLite 而沒攜帶原檔，不能下載。資料庫不是 PDF 備份，也不新增人工批准或 Case 對照。

舊的官方 metadata 查詢／CSV 類別補充仍可能依賴歷史 `registry/sources.json` 的來源登錄；換電腦時需另行設定其來源，本次不擅自改寫歷史 metadata 與登錄。新原檔 API 不依賴那些絕對路徑。

本次搬移測試在同一台電腦的獨立資料根執行，已驗證舊根消失後仍可查詢及重建；沒有聲稱曾在另一台實體電腦部署。正式跨機部署仍需依說明安裝依賴、帶齊資料及設定自己的權杖。
