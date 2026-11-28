# 人工複核與R Code修正API

本功能只確認文件層不受理R Code，不代表正式Case、細表或Sheet已檢核。自動分類JSON、PDF、自動CSV與既有六個唯讀API不被人工修正覆寫。現有42份待確認未建立人工批准。

## 部署與權限

沿用README啟動方式與FOI_DATA_ROOT。建議維護者集中部署複核服務，不要讓組員各自修改一份DB後期待自動同步。

新增環境變數`FOI_REVIEW_PRINCIPALS`預設`[]`，沒有個人複核者就不能寫入。維護者明確授權後可在本機PowerShell程序設定：

```powershell
# 權杖僅留在目前程序環境，不貼到聊天、不放Git、不公開分享。
$reviewToken = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:FOI_REVIEW_PRINCIPALS = ConvertTo-Json -Compress -InputObject @(
    @{ reviewer_id = 'Chris'; token = $reviewToken; role = 'reviewer' }
)
# 同一個PowerShell程序依README啟動API；程式不自動載入.env。
```

原共用`FOI_API_TOKEN`能讀但不能複核寫入。個人token可讀PDF、章節、分類與複核結果，但不能觸發`POST /rcode/classify`或爬蟲。reviewer只能修訂／確認自己的工作與撤銷自己的確認；review_admin另外可附理由撤銷他人確認。建立時由認證綁定owner，不接受body填actor、時間或final_r_codes。新成員須由維護者明確授權，不從Sheet姓名推定。

個人token在啟動時載入，撤銷權限須移除設定並重啟。正式遠端部署應用HTTPS與受控秘密設定；不可共用Chris的個人憑證給組員。

## 路徑

以下路徑前綴均為`/api/v1/rcode`，需Bearer。Swagger `/docs`及`/openapi.json`列出模型與欄位限制。

| 方法 | 路徑 | 用途 |
|---|---|---|
| GET | /reviews/queue | 人工待辦；包含首次未確認及另列的修訂草稿 |
| POST | /reviews | 建立原結果基準與工作，不確認、不自動建立九碼修正 |
| GET | /reviews/{review_id} | 基準、owner、工作／確認版本與ETag |
| POST | /reviews/{review_id}/revisions | 新增完整九碼草稿，舊版不覆寫 |
| POST | /reviews/{review_id}/confirmations | 明確確認最新revision |
| POST | /reviews/{review_id}/withdrawals | 撤銷目前確認，保留歷史 |
| GET | /reviews/{review_id}/history | 事件分頁與完整基準／修訂歷史 |
| GET | /reviewed-results | 有效人工／自動結果並列查詢 |
| GET | /reviewed-results/summary | 同快照篩選統計 |
| GET | /reviewed-results/exports/main.csv | 同快照24欄CSV，不寫回自動匯出檔 |

成功寫入回201及`ETag`；所有寫入必帶不同操作各自的`Idempotency-Key`，同人同key同內容重送取得原回應，異內容409。除建立工作外必帶最新`If-Match`（含雙引號原樣傳回），缺少428、過期412。重送原操作可沿用舊ETag，以冪等鍵找回原回應。

## 前端操作範例

下面程式需由實際授權者在介面核對後觸發，不能在載入頁面時自動確認。`token`由安全登入／維護者配置取得，不硬編碼。`documentId`是`doc-`加64碼PDF SHA，不是Sheet的年-案號。

```javascript
const base = '/api/v1/rcode';
async function call(path, method = 'GET', body, etag) {
  const headers = {Authorization: `Bearer ${token}`};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    headers['Idempotency-Key'] = crypto.randomUUID();
  }
  if (etag) headers['If-Match'] = etag;
  const response = await fetch(base + path, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json();
  if (!response.ok) throw data.error;
  return {data, etag: response.headers.get('ETag'), response};
}

// 先顯示PDF、完整判斷理由及自動分類，讓複核者檢視。
const automatic = await call(`/results/${documentId}?version=${version}`);
const baseSha = automatic.response.headers.get('X-Result-SHA256');
const sections = await call(`/sections/${documentId}`);
const sectionSha = sections.response.headers.get('X-Section-SHA256');
const work = await call('/reviews', 'POST', {
  document_id: documentId, classification_version: version,
  base_result_sha256: baseSha, initial_note: '開始核對本案'
});
const reviewId = work.data.review_id;
```

若工作已存在，409的`error.details.review_id`可取回GET。別人的工作只能讀取；第一版沒有轉派端點。新建立工作只有原機器基準，沒有偽造人工草稿或完成狀態。

儲存修正須帶完整九碼，不可只送改動的一碼：

```json
{
  "base_result_sha256": "取得的64碼原JSON雜湊",
  "proposed_r_code_decisions": {
    "R01":"NO", "R02":"NO", "R03":"YES", "R04":"NO", "R05":"NO",
    "R06":"NO", "R07":"YES", "R08":"NO", "R09":"NO"
  },
  "change_reasons": {"R07":"此處需填複核者依本案原文作出的修改理由"},
  "evidence": [{
    "document_id":"doc-加實際PDF雜湊", "pdf_sha256":"實際PDF雜湊",
    "section_version":"sections-v2", "section_sha256":"章節回應標頭的實際雜湊",
    "page":1, "start":0, "end":20, "quote":"此處必須換成原文的逐字範圍",
    "r_codes":["R03","R07"], "context_role":"current_basis"
  }],
  "scope_notes":"需填本案申請人／請求適用範圍",
  "review_note":"人工備註", "unresolved_reasons":[],
  "full_reasons_reviewed":true, "rebase":false
}
```

上述JSON是欄位示意，雜湊、文字和offset不是可提交的案件答案。所有從原機器或上次修訂改動的碼都需理由，包括UNCLEAR改為NO。引文最多30段、每段4000字，quote逐字保留空白；page/start/end沿用章節spans的頁內Python Unicode code point座標，不是JavaScript UTF-16字元長度。

每個YES確認時都要有`current_basis`或`conditional_current_basis`證據；純`statute_template`／`prior_case_reference`不夠。條件式另填`condition_note`、`scope_note`。引文逐字存在不代表法律語意已由程式審定，仍由實際複核者負責。

```javascript
// revisionBody是使用者完整填寫且核對的草稿，不能自動把UNCLEAR改NO。
const saved = await call(`/reviews/${reviewId}/revisions`, 'POST', revisionBody, work.etag);
// 必須在使用者明確按下確認後才執行；確認完整九碼、無UNCLEAR、至少一YES、無未解理由。
const confirmed = await call(`/reviews/${reviewId}/confirmations`, 'POST', {
  revision_id: saved.data.latest_revision_id,
  base_result_sha256: saved.data.baseline.base_result_sha256,
  full_reasons_reviewed: true, reason: '由複核者填寫確認說明'
}, saved.etag);
// 使用者明確撤銷，不能因缺PDF而阻止停用舊確認。
const withdrawn = await call(`/reviews/${reviewId}/withdrawals`, 'POST', {
  confirmation_event_id: confirmed.data.active_confirmation_event_id,
  reason: '由複核者填寫撤銷原因'
}, confirmed.etag);
```

儲存草稿不生效；已有有效rev1時新增rev2草稿仍採rev1。撤銷後須新增revision再確認，不能重新啟動舊確認。來源bytes改變時為stale，先重新顯示原結果、PDF及章節，由人檢視差異後，以新的`base_result_sha256`及`rebase:true`另存草稿；不自動承襲新分類版本。失效來源的active_revision_id為null；confirmation_revision_id仍保留原確認版本供追溯，不代表可套用。

## 查詢、篩選與CSV

列表及人工queue沿用既有文件、案號、年度、日期、類型、碼、排序篩選，另加`reviewer_id`、`result_source`、`machine_status`、`work_status`、`confirmation_status`、`baseline_status`。`r_code`針對有效碼；`status`及`machine_status`仍為原機器狀態。只有列表／queue有page/page_size，統計及CSV依完整篩選集合。

每列`automatic_result`保留原機器碼，`review`描述人工狀態，`effective_result`明示實際採用的碼與來源；頂層r_codes為有效碼，原六個API仍只讀機器碼。

先GET `/reviewed-results`取得`snapshot_id`，將相同條件與snapshot_id帶給summary及CSV。這是獨立於原results的複合快照；途中確認／撤銷只影響新快照，既有快照保留當時資料，預設900秒、最多8份，過期409後重新載入。不能把原機器快照用在新有效入口。

原機器`needs_review`仍保留42；`human_pending_count`、`active_confirmed_count`、`revision_in_progress_count`、`unresolved_count`及`stale_count`分開。不把已確認後的新草稿混成首次未複核。

CSV仍是主表24欄、UTF-8 BOM，review_note逐列寫來源、人工revision、確認事件、複核者、基準SHA。Case及完整人工檢核欄位維持草稿限制；文件R Code確認不等於整列Case完成。預設可混合自動與人工，只要人工有效資料就加`result_source=human`，統計及CSV也帶相同條件。不得把混合CSV當全量人工Gold。

## 保存、備份與錯誤

首次授權寫入才建立`FOI_DATA_ROOT/api/reviews/reviews.sqlite3`，GET不初始化DB。基準保存原始JSON bytes（API以base64回傳）、章節bytes及SHA；版本、事件、冪等回應只追加。SQLite觸發器拒絕應用程式UPDATE/DELETE，讀取核對事件與資料hash鏈；這不保證能抵抗擁有主機管理權限的人重新改造整份DB。

備份請停止寫入服務後複製整個資料根（含複核DB、分類、章節、原PDF、相對路徑索引），或使用SQLite安全備份API；不要單獨複製一份正在交易的DB。原私人資料包工具不承諾已包含新複核帳本。換機沿用review_store_id，另配個人憑證；第一版不合併不同機器帳本。

標準錯誤`{"error":{"code":"...","message":"...","details":{}}}`：401無憑證，403無寫入／工作權限，404無目標，409基準或冪等衝突，412舊ETag，428缺ETag，413超過1MB，422證據／九碼／確認條件不足，503帳本／來源不可驗證。原已建立帳本遺失或損毀會503，不假裝沒有人工紀錄。撤銷不要求原PDF仍可讀。

本次僅隔離合成資料確認／撤銷驗收，沒有代Chris或任何真實案件簽核，也沒有修改Sheet或正式映射。
