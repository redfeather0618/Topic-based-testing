# 前端組員 API 串接教學

本版提供爬蟲、文件層R Code分類，以及獨立的人工標註快照查詢。現行分類版本為rcode-full-reasons-10。需由後端啟動服務並提供實際網址；尚未部署公網。前端畫面由組員製作，本repo提供API及可執行用戶端。

## 0. 這次應串接的完整流程

前端先選民國年度、起訖日期與文件類型，再建立爬蟲任務。日期使用西元YYYY-MM-DD，起訖須同時提供且都在指定民國年度內；跨年度請分成多個任務。未提供日期則查整年。

```json
{
  "roc_year": 114,
  "start_date": "2025-02-07",
  "end_date": "2025-02-07",
  "document_types": "all"
}
```

| document_types | 下載 | 後續R Code分類 |
|---|---|---|
| all | 評議決定書及不受理決定書 | 只分類不受理決定書 |
| decision | 評議決定書 | 跳過分類 |
| inadmissible | 不受理決定書 | 自動分類 |

兩類原檔分別位於`pdfs/roc年度/評議決定書/爭議類別/`與`pdfs/roc年度/不受理決定書/爭議類別/`；HTTP不接受前端任意指定本機輸出路徑。`decision`是文件種類，不等於Case結果受理。

### 任務完成後讀分類

```javascript
const job = await api.createJob({
  roc_year: 114, start_date: "2025-02-07", end_date: "2025-02-07", document_types: "all",
}, crypto.randomUUID()); // 同一次操作重送時，請保存並重用此鍵。
const done = await api.waitForJob(job.job_id, {
  onUpdate: value => console.log(value.progress.stage),
});
for (const item of done.classification?.items ?? []) {
  if (item.status === "skipped") continue; // 評議決定書不標不受理碼。
  if (!item.result_url) { console.warn(item.error); continue; }
  const response = await fetch(`${baseUrl}${item.result_url}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error?.message ?? `HTTP ${response.status}`);
  console.log(result.r_codes, result.uncertain_codes, result.evidence);
}
```

以上接續下方`createCrawlerClient`的api物件；baseUrl不含結尾斜線。爬蟲succeeded只代表爬取完整，分類可能needs_review；不能把任務完成顯示成人工已檢核。無合法批次授權時不要呼叫爬蟲端點，可先使用下列本機合法PDF上傳流程。現行程式未讀取FOI_CRAWL_AUTHORIZED，不能用該變數停用爬蟲。

### 已有PDF：直接分類與查詢

```javascript
// file可直接來自<input type="file" accept="application/pdf">。
const response = await fetch(`${baseUrl}/api/v1/rcode/classify`, {
  method: "POST",
  headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/pdf" },
  body: file, // 原始PDF，不是FormData，也不是JSON或base64。
});
const result = await response.json();
if (!response.ok) throw new Error(result.error?.message ?? `HTTP ${response.status}`);
const detail = await fetch(
  `${baseUrl}/api/v1/rcode/results/${encodeURIComponent(result.document_id)}`,
  { headers: { Authorization: `Bearer ${token}` } },
);
if (!detail.ok) throw new Error(`HTTP ${detail.status}`);
console.log(await detail.json());
```

| 分類端點 | 用途 |
|---|---|
| POST /api/v1/rcode/classify | 原始PDF直接分類、保存；20MB／100頁／10萬擷取字元限制 |
| GET /api/v1/rcode/results/{document_id} | 讀取目前分類版本；可加version查歷史 |
| GET /api/v1/rcode/sections/{document_id} | 主文、完整理由、原始文字與段落座標 |
| GET /api/v1/rcode/records/{record_id}/versions | 官方記錄的事件歷史，非正式Case對照 |

回應欄位節錄（示意值，不是人工標註）：

```json
{
  "document_id": "doc-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "version": "rcode-full-reasons-10",
  "status": "classified",
  "r_codes": ["R01", "R06"],
  "uncertain_codes": [],
  "review_reasons": [],
  "analysis_case_number": "115-999999",
  "analysis_case_numbers": ["115-999999"],
  "human_review_status": "not_performed",
  "effective_case_mapping": false,
  "model_used": false
}
```

完整回應另有原始SHA-256、頁數與evidence。evidence包含page（從1開始）、start/end（從0開始，end不包含）、quote原文、role及對應r_codes。以原始擷取文字定位，不把模型轉述當原文。分析案號採PDF首頁；多案號時analysis_case_number可能為null，請讀analysis_case_numbers。

| status | 前端呈現 |
|---|---|
| classified | 機器文件層分類完成，仍不代表人工批准 |
| needs_review | 同時顯示已確認碼、待確認碼及原因；不得自行補值 |
| out_of_scope | 非不受理決定書，不進入R Code主表 |

錯誤使用原有`{"error":{"code":...,"message":...,"details":...}}`封裝；401檢查權杖、404檢查document_id與分類版本、413為超過上傳大小、422為PDF無法解析或超過解析限制。掃描檔無文字時可能needs_review；本版沒有自動OCR。

API分類明細回JSON；新增唯讀分類列表、篩選、統計、待確認清單與CSV下載，見[結果管理API](readonly-results-api.md)。爬蟲及上傳仍自動更新原本的24欄CSV；下載端點使用同一快照篩選產生回應，不覆寫原檔，沒有.xlsx端點。

## 1. 取得連線資訊

向後端維護者取得服務根網址、開發權杖與允許的前端來源。啟動方法見[API維運指南](api-operations.md)。例如http://localhost:8000只是本機格式；後端在另一台電腦時，改用對方提供的IP，localhost會指向你自己的電腦。

- `/docs`：互動文件，Authorize輸入權杖。POST會真的建立爬取工作。
- `/openapi.json`：執行中服務的機器契約；repo亦提供[OpenAPI快照](reference/openapi.json)。
- `/health`：公開存活檢查，不代表資料完整或官方網站正常。
- 業務路由一律帶 `Authorization: Bearer <token>`。權杖在執行時提供，不硬編碼或提交Git。

前端來源須與FOI_ALLOWED_ORIGINS精確符合，例如http://localhost:5173。CORS錯誤請後端調整並重啟，不使用mode=no-cors規避。共用開發權杖會出現在瀏覽器請求中，不等於正式使用者登入。

## 2. 已實作的端點

| 方法與路徑 | 用途與成功回應 |
|---|---|
| GET /api/v1/documents | 200，文件清單與分頁 |
| GET /api/v1/documents/{record_id} | 200，單份文件與官方PDF連結 |
| POST /api/v1/crawl-jobs | 202，任務物件，Location為相對狀態網址 |
| GET /api/v1/crawl-jobs/{job_id} | 200，任務進度與驗證結果 |

文件id是官方record_id，不是人工標註Case ID。回應沒有本機路徑，PDF使用source_pdf_url開啟官方網址；本版不提供本機PDF下載端點。

## 3. 載入可執行範例與查詢

[examples/crawler-client.mjs](../examples/crawler-client.mjs)可匯入現代瀏覽器模組或Node.js 20.3以上。網址與token由開發設定／輸入介面傳入。以下await放在模組或async函式中，匯入路徑依前端目錄調整。

```javascript
import { createCrawlerClient } from "./examples/crawler-client.mjs";
// baseUrl及token由執行時設定提供，不在程式內填真實憑證。
const api = createCrawlerClient(baseUrl, token);
const page = await api.listDocuments({
  roc_year: 114, document_type: "inadmissible", page: 1, page_size: 20,
});
console.log(page.items, page.total);
if (page.catalog_stale) console.warn(page.warnings);
if (page.items.length) {
  const document = await api.getDocument(page.items[0].id);
  console.log(document.case_number, document.source_pdf_url);
}
```

| 查詢／回應欄位 | 中文說明 |
|---|---|
| roc_year | 民國決定年度；與案號年度不同 |
| document_type | decision＝評議決定書；inadmissible＝不受理；省略為全部 |
| case_number | 案號子字串篩選 |
| dispute_category | 完整爭議類型標籤，精確比對 |
| page / page_size | 第1頁起；預設20、最多100筆 |
| items / total | 本頁資料／符合篩選的去重文件數 |
| catalog_updated_at | 最近成功建立索引的時間 |
| catalog_stale / warnings | 更新失敗時保留上次資料；畫面須提示可能過期 |
| collection_complete | 所屬蒐集批次的完整性，不是標註完成狀態 |
| decision_date / decision_date_raw | 西元日期或null／原文日期 |

依決定日期降冪、同日id升冪；未知日期在最後。重複id取較新有效crawled_at，同時刻以檔名升冪第一筆為準。明細以X-Catalog-Stale回應標頭標示索引是否過期；範例getDocument回傳主體，需要該標頭時可直接fetch，或先查清單的catalog_stale。只有索引首次無法載入才回503；正常空資料回items=[]、total=0。

## 4. 建立補抓任務與輪詢

以下呼叫會真正開始爬取，請使用維護者核定的日期範圍。建立請求的document_types是複數，可填all、decision、inadmissible；查文件的document_type是單數，不接受all。

```javascript
// 同一次操作網路重送時，保存並重用這個鍵與參數。
const requestKey = crypto.randomUUID();
const job = await api.createJob({
  roc_year: 114, document_types: "all",
  start_date: "2025-02-07", end_date: "2025-02-07",
}, requestKey);
console.log(job.job_id, job.status_url); // 保存job_id；202不是已完成。
const controller = new AbortController();
const result = await api.waitForJob(job.job_id, {
  signal: controller.signal,
  intervalMs: 2000, timeoutMs: 600000,
  onUpdate: state => console.log(state.status, state.progress),
});
console.log(result.status, result.validation, result.error);
// 離開頁面時可呼叫controller.abort()，只停止前端輪詢，不會取消爬取。
```

crypto.randomUUID需要瀏覽器安全環境（HTTPS或localhost）；一般內網HTTP請使用前端既有UUID工具產生鍵。用戶端輪詢需要AbortSignal.timeout及AbortSignal.any支援。

年度須是JSON整數、介於民國100年至台北時區當年。起訖日須成對提供、使用西元YYYY-MM-DD、同屬指定年度且起日不晚於迄日；都省略則查全年。僅人壽保險；API固定補抓策略，不接受自訂路徑、任意網址、覆寫或刪除選項。

| status | 前端呈現 |
|---|---|
| queued | 已保存，等待單一工作者開始 |
| running | 執行中，顯示階段與筆數 |
| succeeded | 已結束且validation.complete=true |
| partial | 已結束但資料不完整，顯示驗證摘要 |
| failed | 已失敗，顯示error.message並保存job_id |
| interrupted | 服務中斷後恢復辨識，不會自動重跑 |

階段stage為preflight、querying、downloading、validating、finished。progress提供query_batches_completed、records_discovered、downloads_processed、downloads_total、download_failures。未知總數是null，不猜整體百分比；已處理筆數包括下載失敗，不能當成功數。即使下載數達100%，仍須等驗證。validation包含complete、scope_status、unique_record_count、metadata_error_count及pdf_error_count；未驗證前為null。

建議每2秒查詢，四個終結狀態均停止。超時或離開頁面後，保存job_id，稍後用getJob或waitForJob接續，不要直接重建任務。HTTP斷線也不表示後端停止。

Idempotency-Key為1至128個不含空白的ASCII字元。同鍵同參數永遠回原任務；同鍵不同參數回409。同範圍仍活躍時，即使不同鍵也共用原任務；不同範圍活躍時回409並提供active_job_id。既有任務結束後，要補抓新資料需用新鍵。第一版不累積多任務等待佇列，沒有取消或歷史任務列表端點。

## 5. 錯誤處理

```json
{"error":{"code":"unauthorized","message":"缺少或無效的存取權杖","details":{}}}
```

用戶端在非2xx丟出Error，含status、code、details；網路錯誤可能沒有HTTP狀態。欄位格式錯誤的details.fields提供field與type，不回顯輸入值。

| 狀況 | 處理方式 |
|---|---|
| 連線失敗／CORS | 確認後端已啟動、主機網址、允許來源與網路 |
| 400／422 | 檢查JSON、年度、日期與欄位限制 |
| 401 | 更新權杖，不無限重試 |
| 404 | 文件或任務不存在，重新選取 |
| 409 | 忙碌或冪等鍵衝突；保存原任務，勿連續重建 |
| 503 | 索引／服務暫不可用，不能顯示全零 |
| 其他5xx／非JSON | 顯示服務失敗，保存狀態供回報 |

failed任務的error屬任務主體，查詢HTTP仍是200。crawler_busy表示CLI等程序占用共用寫入鎖；待另一程序結束後使用新鍵補抓。不要把HTTP200等同資料蒐集成功。

## 6. 尚未交付與組員驗收

標註統計與案件明細已實作，完整端點、資料版本、篩選與可執行範例見[統計 API 教學](annotations-api.md)。相似案件與chatbot仍未實作；R01／R02／R06／R09的細部規則及細表仍暫緩，不影響現行九碼文件層Screening。

組員串接時依序核對列表／分頁／明細、空清單與錯誤區分、核定小範圍任務、輪詢及終結狀態、401／409／422／503、CORS與離開頁面停止輪詢。已完成[空資料根官方真實爬取驗收](crawl-first-live-acceptance.md)及[唯讀結果副本驗收](readonly-results-acceptance.md)；組員的實際部署網路仍需各自驗收。歷史驗證見[驗證紀錄](validation.md)。

## 原始PDF串接

新增文件雜湊索引及受權杖保護的原檔預覽／下載 API，受理與不受理均可查詢。請參閱 [完整接法與搬移說明](portable-documents.md)。原本以 record_id 查詢官方 metadata 的介面維持原樣。

## 分類結果唯讀管理

六個新GET、snapshot_id共用方式、重複r_code篩選及下載範例見[完整接法](readonly-results-api.md)。同案號不同PDF SHA分開計數，42份待確認保持原狀，不新增人工批准或正式映射。

## 人工複核與分類修正

新增十個獨立複核／有效結果端點，操作及權限設定見[人工複核API接法](human-review-api.md)。原六個唯讀API、原機器CSV及42份待確認維持原意；需要個人授權才能寫入，不會因升級而自動簽核。

## 九碼細表草稿

新增分類後自動排程的R01～R09獨立細表流程，已有人工作業不重做。設定、四個API、各碼CSV與待確認邊界見[九碼細表接法](detail-workflows.md)。需準備授權規則快照及本機Ollama；不回寫Sheet或正式映射。


九碼細表管理新增13個端點；原四個細表工作端點保留。完整欄位、快照、複核與CSV範例見[細表管理API](detail-management-api.md)。

### 同一份 PDF 有多個首頁案號

結果列表及單份分類 API 的 `case_aliases` 會依序提供各首頁案號及對應的 `<案號>-C1`。以 API 的 `document_id` 查詢原始 PDF、章節與細表，各案號共用同一份內容及標註。列表和統計仍以 PDF 版本計數，兩個 PDF 雜湊會保留兩個版本。

主表及待確認 CSV 會依案號各列一筆，保留原始案號文字及 PDF 雜湊。下載時指定 `case_number` 或 `case_year` 只匯出符合條件的案號列。`X-Result-Count` 是 CSV 資料列數。各列屬機器草稿，人工紀錄照既有流程管理。
