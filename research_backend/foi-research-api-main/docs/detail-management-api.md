# 細表管理、人工複核與有效版本CSV

本功能沿用既有R03、R04、R05、R07、R08細表草稿，不重新分類或呼叫模型。主表分類、Google Sheet、既有人工答案及正式Case映射保持獨立。

## 先分清楚三種資料

- `automatic_draft`：模型原始草稿，工作輸出不可覆寫。
- `human_existing`：先前已匯入的人工資料；已完成檢核者沿用，不要求再檢一次。
- `human_revision`：授權複核者另外確認的文件細表修訂，追加儲存，可撤銷並保留歷史。

目前10份草稿尚未正式對照Case，`case_id=null`、`formal_case_mapping=false`。文件內容確認不等於正式Case批准，CSV的Case人工完成欄不因此自動變成完成。主表42份待確認與細表待確認項目是不同清單。

## 登錄既有草稿

在repo根目錄，啟用原有虛擬環境並設定正確的資料根。以下路徑請替換成自己的資料包及資料根：

```powershell
python -m foi_details.import_drafts --data-root "D:/foi-data" --bundle "D:/private-draft-bundle"
python -m foi_details.import_drafts --data-root "D:/foi-data" --bundle "D:/private-draft-bundle" --apply
```

第一個指令只驗證；第二個才登錄。資料包需包含manifest、封存雜湊、原始輸入及預測。先逐份核對整包雜湊、分類、章節、PDF及引文，再一次交易寫入。模型回答及原流程版本原樣保留；同PDF同來源的多碼合併一個工作，不讓碼別互相遮蔽。重送同一資料包沿用工作ID，不排入模型佇列。

登錄資料庫：`FOI_DATA_ROOT/api/details/jobs.sqlite3`。人工複核獨立放在`FOI_DATA_ROOT/api/details/review-ledger/reviews.sqlite3`。原PDF位置由既有文件索引查找，搬移整個資料根後仍可使用；不要單獨搬走資料庫卻漏掉PDF、分類及章節檔案。

## 啟動及身分

沿用[操作文件](api-operations.md)的啟動方式，以及主表人工複核的`FOI_REVIEW_PRINCIPALS`設定。一般`FOI_API_TOKEN`只能查詢細表，不能寫入複核。每位複核者使用各自權杖，API從身分設定取得人員ID與伺服器時間；請求不得代填姓名、時間或正式映射。

原有四個細表工作API仍保留。下列端點全部以`/api/v1/details`為前綴，需`Authorization: Bearer <權杖>`。啟動後可至`/docs`查看實際OpenAPI。

## 查詢與匯出API

|方法|路徑|用途|
|---|---|---|
|GET|`/results`|分頁查原稿、工作稿及有效欄位|
|GET|`/items/{detail_item_id}`|單筆原文、來源連結及模型工作連結|
|GET|`/summary`|相同快照、相同篩選的統計|
|GET|`/filter-options`|可用碼別、年度、版本及待確認原因|
|GET|`/reviews/queue`|尚未確認或有新修訂的項目|
|GET|`/exports/{r_code}.csv`|下載原始／有效內容CSV|
|GET|`/exports/{r_code}.manifest.json`|CSV逐列來源與確認版本|

共同篩選：`document_id`、`detail_job_id`、`case_number`、`case_year`、`r_code`、`workflow_version`、`classification_version`、`rule_source_version`、`result_source`、`work_status`、`confirmation_status`、`baseline_status`、`reviewer_id`、`review_reason`、`view`。分頁使用`page`及`page_size`（上限100），排序`sort_order=asc|desc`。`view=effective`為預設，`view=original`讀不可變原稿。

`case_number`是PDF分析案號（例如`115-1285`），不代表已建立正式Case。預設採最新工作所屬的完整來源版本，再逐碼選擇最新候選；同一來源分批登錄不同碼仍保留，同來源、同規則已完成的人工項目優先保留。指定`detail_job_id`可查看歷史工作，不把不同分類版本拼成一份有效資料。

### 快照與欄位

列表回傳`items`、`total`、`snapshot_id`、快照時間、`applied_filters`，計數單位固定`detail_item`，不是Case數。統計另提供`total_pdf_versions`、`by_r_code`、`human_confirmed_items`、`preserved_completed_items`及`human_pending_items`。

每項包含：

- 身分與來源：`detail_item_id`、`detail_job_id`、`detail_result_sha256`、`document_id`、`pdf_sha256`、碼別及規則／分類／流程版本。
- 欄位與證據：`original_fields`、`working_fields`、`effective_fields`、所選`fields`，以及原稿／有效原文。
- 狀態：`result_source`、`work_status`、`confirmation_status`、`content_review_status`、`baseline_status`、`human_pending`、`revision_in_progress`、`qc_flags`、`validation_flags`。
- 追溯：`review_id`、`active_revision_id`、`active_confirmation_event_id`、`reviewer_id`、`pdf_url`、`sections_url`。

前端先取得列表的`snapshot_id`，將相同篩選和快照傳給統計及下載。快照保存15分鐘、每個服務程序最多8份；來源或複核變動後回409，需重新取得列表。多worker請保持同一程序連線或採單worker；快照目前不是跨程序共享。

```javascript
const base = 'http://localhost:8000/api/v1/details';
const headers = {Authorization: `Bearer ${readToken}`};
const filters = new URLSearchParams({r_code: 'R04', view: 'effective'});
const page = await fetch(`${base}/results?${filters}`, {headers}).then(r => r.json());
filters.set('snapshot_id', page.snapshot_id);
const stats = await fetch(`${base}/summary?${filters}`, {headers}).then(r => r.json());
const csvResponse = await fetch(`${base}/exports/R04.csv?${filters}`, {headers});
const csvBlob = await csvResponse.blob();
const manifest = await fetch(`${base}/exports/R04.manifest.json?${filters}`, {headers}).then(r => r.json());
// 請檢查HTTP狀態；409表示重新查詢，503表示來源目前不可驗證。
```

CSV不受分頁限制，欄位順序沿用Sheet：R03為7欄、R04為9欄、R05為12欄、R07為9欄、R08為4欄；UTF-8 BOM，危險公式字首加引號保護。manifest提供`csv_sha256`、`row_count`，每列附`csv_row`、項目／工作ID、輸出SHA、修訂、確認事件、複核者及PDF連結。CSV不額外插入管理欄位。回應標頭包括`X-Snapshot-Id`、`X-Result-Count`、`X-CSV-SHA256`、`X-Detail-View`。

## 人工複核API

|方法|路徑|用途|
|---|---|---|
|POST|`/reviews`|凍結來源基準，尚未確認|
|GET|`/reviews/{review_id}`|讀取工作稿、有效修訂及ETag|
|GET|`/reviews/{review_id}/history`|讀取追加歷史；支援分頁|
|POST|`/reviews/{review_id}/revisions`|保存完整欄位修訂及原文依據|
|POST|`/reviews/{review_id}/confirmations`|明確確認最新修訂|
|POST|`/reviews/{review_id}/withdrawals`|撤銷目前確認，保留歷史|

所有POST必須提供`Idempotency-Key`（1至128個無空白ASCII字元）；修改既有複核另需`If-Match`，值來自上次回應的ETag。成功201。同鍵同內容重送不新增事件，同鍵異內容409，過期ETag為412，未提供為428。權限沿用主表：一般讀取權杖禁止寫入，修訂及確認僅限建立者；撤銷可由建立者或管理員執行。

### R03範例

先從列表取得`item`，以複核者權杖操作。範例中的原文位置必須換成此項真正的完整依據，不可直接照抄其他案件。

```javascript
const writeHeaders = {Authorization: `Bearer ${reviewerToken}`, 'Content-Type': 'application/json'};
async function submit(path, body, etag) {
  const response = await fetch(base + path, {
    method: 'POST',
    headers: {...writeHeaders, 'Idempotency-Key': crypto.randomUUID(), ...(etag ? {'If-Match': etag} : {})},
    body: JSON.stringify(body)
  });
  const value = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(value));
  return {value, etag: response.headers.get('ETag')};
}
let state = await submit('/reviews', {
  detail_item_id: item.detail_item_id,
  base_detail_result_sha256: item.detail_result_sha256,
  initial_note: '核對此PDF文件細表候選'
});
const rid = state.value.review_id;
const anchor = item.original_evidence[0];
state = await submit(`/reviews/${rid}/revisions`, {
  base_detail_result_sha256: item.detail_result_sha256,
  proposed_fields: {'先行申訴缺失類型': '無本案先行申訴紀錄'},
  evidence: [{
    document_id: item.document_id, pdf_sha256: item.pdf_sha256,
    section_sha256: state.value.baseline.section_sha256,
    page: anchor.page, start: anchor.start, end: anchor.end, quote: anchor.quote,
    field_names: ['先行申訴缺失類型'], context_role: 'current_basis'
  }],
  change_reasons: {'先行申訴缺失類型': '依完整判斷理由核對'},
  null_reasons: {}, unresolved_reasons: [],
  scope_notes: '已核對此請求的適用範圍',
  full_reasons_reviewed: true
}, state.etag);
// 複核者實際閱讀並確認後，才送出下一步；不能自動代簽。
state = await submit(`/reviews/${rid}/confirmations`, {
  base_detail_result_sha256: item.detail_result_sha256,
  revision_id: state.value.latest_revision_id,
  full_reasons_reviewed: true, reason: '本人確認文件內容'
}, state.etag);
// 如需撤銷，明確送出本次有效確認事件；原始草稿、舊修訂與歷史都保留。
state = await submit(`/reviews/${rid}/withdrawals`, {
  confirmation_event_id: state.value.active_confirmation_event_id,
  reason: '撤銷原因'
}, state.etag);
```

`proposed_fields`須完整提供該碼所有可編輯欄位，不能只PATCH單一欄位；相隔日數由程式計算，不可手填。欄位異動須有`change_reasons`。證據頁碼從1起，字元座標從0起，`end`不含尾端；必須與原始章節逐字相符，法條模板不能單獨支持事實欄位。

`context_role`允許`current_basis`、`conditional_current_basis`、`prior_case_reference`、`statute_template`。空白欄位使用null及`null_reasons`：`legal_absence`僅限原文真正未記載的日期，`pending_policy`表示順位未決、`source_unavailable`表示來源不足、`scope_unclear`表示範圍未明。日期只記載部分年月、日期多義或來源已有可用日期但留空，都不能以legal_absence清除檢核。

保存修訂不代表確認；未解欄位、兩項日期順位及範圍疑義會保存在`validation_flags`，確認時拒絕422。新工作稿不抹除舊有效確認。撤銷後有效視圖回到原始資料，舊確認保留在歷史；已撤銷修訂不能直接重新啟用，須新建修訂再明確確認。

## 仍待決定的兩項日期順位

1. R04、114-3251：申請書申訴日期6月18日與業者立案6月19日，尚未選定順位。
2. R05、115-1617：業者1月5日與同年1月26日兩次回覆，尚未選定適用回覆。

兩者維持空值與待確認，不以猜測或代簽解決。原始草稿仍記錄當時v7的QC；人工修訂驗證採目前日期事件檢核，保留日期政策阻擋，不改寫原模型紀錄。

## 驗收與限制

詳見[本次驗收](detail-management-acceptance.md)。真實10份只登錄草稿及唯讀查詢；確認、撤銷、CSV一致性與搬移測試使用隔離合成資料，不能宣稱10份已通過人工檢核。跨請求範圍、正式Case對照及尚未決定的日期政策仍須另外處理。


## v11九碼擴充

排程、查詢、篩選、複核及CSV的`r_code`現支援R01～R09，URL與原五碼欄位不變。四碼欄位及規則權限見[細表流程](detail-workflows.md#v11r01r02r06r09程序情境細表)。例如：

```http
GET /api/v1/details/results?r_code=R06
GET /api/v1/details/summary?r_code=R06
GET /api/v1/details/reviews/queue?r_code=R06
GET /api/v1/details/exports/R06.csv?view=effective
GET /api/v1/details/exports/R06.manifest.json?view=effective
```

請帶讀取權杖；列表與CSV應使用同一`snapshot_id`及篩選。CSV列對照用manifest內的`detail_item_id`，不可假定不同回應的順序相同。CSV保留既有防公式注入規則：原文開頭為`= + - @`時加單引號，API及原PDF原文不變。

R01既有人工細表三個業務欄位、原文、人員與檢核狀態原樣保存。新三碼是專案核准程序情境，不宣稱Sheet已有正式細表。自動草稿的案件編號仍空白，由manifest提供document_id、PDF URL和版本；不得自行填C1來冒充正式對照。

人工修訂須提供該碼全部欄位及每欄證據。R02／R06／R09的`適用條件`真正未記載時可用null配`null_reasons.適用條件=legal_absence`；其他必填業務欄位不能藉此清除檢核。僅R09適用依據允許法條模板，事實欄位不允許。保存修訂、確認、撤銷及不可變歷史沿用原流程；本次未執行真實人工確認。

兩項日期順位及主表42份待確認照舊保留；九碼草稿支援不等於九碼已完成準確率驗收。
