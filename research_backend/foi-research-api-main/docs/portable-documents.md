# 原始文件索引與跨電腦部署

## 保存方式

原始 PDF 仍是檔案，不塞入資料庫。`FOI_DATA_ROOT/api/documents.sqlite3` 是可重建的位置索引，只保存完整 SHA-256 文件 ID、資料根內相對路徑及檔案長度。受理與不受理 PDF 都收錄；是否執行 R Code 分類是另一件事，受理文件不自動分類。

文件 ID 是 `doc-` 加完整 SHA-256，不以案號或檔名作主鍵。同案號、不同 bytes 保持不同文件；相同 bytes 可有多個位置。讀取原檔時重新核對 SHA-256，不能用同名檔補缺檔。本索引不建立正式 Case 映射或人工檢核紀錄。

## 新資料接入

爬蟲成功下載的兩類文件，都先核對來源紀錄的 SHA-256，再建立原檔位置索引。爬蟲工作結果的 `classification.document_index` 提供 `record_id`、`document_id`、`status`；`source_unverified` 代表路徑、檔案或來源雜湊未確認，不會製造文件對照。

既有 `POST /api/v1/rcode/classify` 解析成功後，將上傳原始 bytes 封存在 `pdfs/uploads/<SHA-256>.pdf`。重複上傳可沿用分類快取，同時補存原檔，不改寫分類 JSON。爬蟲檔案則直接索引原位置，不再複製一次。原檔封存不會改寫 PDF metadata 或內容。

## 原檔 API

兩個新介面都需要 `Authorization: Bearer <權杖>`：

| 方法 | 路徑 | 用途 |
|---|---|---|
| GET | `/api/v1/rcode/documents/{document_id}` | 查詢原檔狀態、雜湊、可用的分類版本及原檔 URL |
| GET | `/api/v1/rcode/documents/{document_id}/pdf` | 以 inline 回傳完整原始 PDF |
| GET | `/api/v1/rcode/documents/{document_id}/pdf?download=true` | 以 attachment 回傳原始 PDF |

`document_id` 可取自分類結果、爬蟲工作結果的 `document_index`，或 CSV `review_note` 的「API文件ID」。它與既有 `/api/v1/documents/{record_id}` 的官方記錄 ID 不同。

查詢資訊範例：

```json
{
  "document_id": "doc-<64位SHA-256>",
  "sha256": "<64位SHA-256>",
  "available": true,
  "original_status": "available",
  "classification_versions": [],
  "pdf_url": "/api/v1/rcode/documents/doc-<64位SHA-256>/pdf"
}
```

受理文件沒有分類版本是正常情況。缺檔的資訊查詢仍會回傳 `available=false`、`original_status=missing`；原檔下載回 404。原位置內容變動且沒有其他相符副本時，下載回 409 `pdf_integrity_error`。資訊查詢會顯示 `integrity_error`。文件 ID 格式錯誤回 422，未授權回 401。PDF 的 ETag 使用原始 SHA-256；目前完整回傳，不提供 Range 分段下載。

前端不能用帶 Bearer token 的一般超連結直接下載，可用 fetch 取得 Blob：

```javascript
const response = await fetch(`${apiBase}${pdfUrl}?download=true`, {
  headers: { Authorization: `Bearer ${token}` }
});
if (!response.ok) throw new Error(`讀取PDF失敗：${response.status}`);
const blobUrl = URL.createObjectURL(await response.blob());
// 預覽可指定給 iframe.src；下載可建立 a 元素並設定 download。
const link = document.createElement('a');
link.href = blobUrl;
link.download = `${documentId}.pdf`;
link.click();
// 使用結束後才呼叫 URL.revokeObjectURL(blobUrl)。
```

權杖不得放進 URL 或 Git。前端來源需列入 `FOI_ALLOWED_ORIGINS`。

## 換電腦、換資料根目錄

先停止舊服務及寫入中的爬蟲工作，取得一致的資料副本。需帶走：

- `pdfs/`：受理、不受理及上傳原檔，保留相對目錄。
- `api/rcode/<分類版本>/doc-*.json`：既有機器分類，不重新分類。
- `api/sections/`：既有章節解析快取。
- `api/documents.sqlite3` 可直接帶走，也可以不帶，再重建。

新電腦設定自己的資料根及權杖，不沿用別人的本機憑證檔：

```powershell
$env:FOI_DATA_ROOT = 'D:\FOI-data'
# FOI_API_TOKEN 請透過本機安全方式設定，勿貼進聊天或版本庫。
.venv/Scripts/python.exe -X utf8 -B -m foi_storage.documents --data-root "$env:FOI_DATA_ROOT"
.venv/Scripts/python.exe -X utf8 -B -m foi_api --host 127.0.0.1 --port 8000
```

若相對目錄不變，舊資料庫可直接使用；若移動了資料根內子目錄，重建索引即可。不改寫原檔、不重跑分類。重建結果的 `documents` 是唯一 bytes 版本數，`locations` 是實體檔案位置數；`errors` 必須檢查，非空不得宣稱全數成功。

**範圍限制：**重建只掃描新資料根內的 `pdfs/`，不自動取用其他磁碟或歷史來源資料夾。只有資料庫而沒搬 PDF，無法下載原檔。舊來源登錄 `registry/sources.json`、歷史搬移清單和爬蟲 metadata 可能仍有絕對路徑；新原檔 API 不依賴它們，但既有官方 metadata 查詢與 CSV 的來源類別補充仍需在新電腦重新設定來源登錄，不能把它們當成本次已移植的部分。人工標註資料另依既有唯讀部署方式處理，不混進文件索引。

## 歷史匯入副本（目前不再使用）

2026-11-24起，依維護者要求，現行資料以已歸納好的年度／文件類型／爭議類型目錄為準。`pdfs/imports`的歷史副本及對應分類快取退出有效資料範圍；不再執行`--import-root`，也不自動從封存、舊資料包或歷史目錄搬回、恢復或重新匯入。

原匯入能力只保留為舊版程式介面，不代表目前工作流程的建議操作。新資料請透過正常爬蟲流程下載、保存分類目錄、建立索引及處理不受理標註。歷史驗收文件中的匯入數量僅記錄當時狀態，不能當成現行資料範圍。

## 驗收

```powershell
.venv/Scripts/python.exe -X utf8 -B -m pytest -q -p no:cacheprovider
$env:PYTHONPATH = (Get-Location).Path
.venv/Scripts/python.exe -X utf8 -B scripts/verify_portable_documents.py --data-root "$env:FOI_DATA_ROOT" --output deliverables/portable-verification
```

真實驗收會將受理及不受理樣本複製到隔離目錄，再搬移資料根，分別測試舊資料庫及刪除後重建資料庫的 API 回傳 bytes，並核對原檔與既有分類 JSON 不變。它不執行分類或爬蟲。驗收輸出不應提交 Git。
