# 九碼細表草稿流程與API

現行主表分類維持`rcode-full-reasons-10`，章節維持`sections-v2`。新細表工作使用`detail-workflows-v17`，九碼皆改為欄位小任務與局部重試，詳細任務表、狀態與重試方式見[九碼任務拆分](detail-task-workflow.md)。使用已保存分類與完整判斷理由，不重判主表、不改Sheet、不建立正式Case映射、不代簽。

## 流程

爬蟲／上傳 → 原PDF保存與章節切分 → 主表多碼分類 → 細表工作排程 → 各碼獨立整理 → 欄位／原文／日期QC → 草稿與CSV。

分類完成只排程，不等待模型。API啟動時有獨立細表背景工作者；命令列爬蟲沒有API服務時，工作會保留queued，之後啟動API或執行CLI worker。細表失敗不會覆寫已保存分類；排程本身失敗會明確回503 `DETAIL_QUEUE_FAILED`，不能假裝PDF解析失敗或細表成功。

## 規則與人工來源

唯讀使用既有封存快照及相鄰`snapshot.sha256`，載入時驗證SHA。維護者本機預設可沿用`data/annotations/20261016-naming/snapshot.json`；該檔不隨Git提供。其他部署須明確指定合法取得的快照：

```powershell
$env:FOI_DETAIL_SOURCE_SNAPSHOT = 'C:\FOI-rules\snapshot.json'
$env:FOI_DETAIL_MODEL = 'qwen3.5:9b'
$env:FOI_DETAIL_OLLAMA_URL = 'http://127.0.0.1:11434'
$env:FOI_DETAIL_TIMEOUT = '180'
```

程式不自動載入.env，不下載模型，不要求雲端權杖，只允許本機Ollama。已安裝9B模型優先沿用；模型、來源或原文版本變更會產生新工作指紋，不會改寫舊輸出。

專屬規則為五碼欄位來源，保留總覽過時狀態差異。快照缺少時回`RULE_SOURCE_UNAVAILABLE`待確認；來源SHA錯誤不可冒充有效規則。換機須另準備授權規則／人工快照與其SHA檔，單純clone沒有這些私有來源。

## 已完成的資料不重做

既有19筆細表原內容保留，其中15筆主表及細表皆完成檢核，不呼叫模型、不產生新簽核。R07原本未完成者維持原狀；R08四欄沒有獨立檢核狀態，不從主表姓名或完成狀態代簽。

`result_source=human_existing`只表示引用已有人工內容；`source_review_completed`描述原來源的主／細檢核是否都完成。以案號找到人工資料只作參照，沒有精確PDF版本綁定時，會明示`pdf_binding_status=unverified_reference`、`case_link_status=unconfirmed`與`HUMAN_REFERENCE_NOT_BOUND_TO_PDF_VERSION`。這不是要求重標內容，也不是恢復正式映射。工作可為`reference_only`，原資料仍是preserved。

同案號不同PDF不可因此共用已驗證身分。尚無Case範圍的新案件`case_id=null`，保留`CASE_SCOPE_UNCONFIRMED`，不自行創建C1。

## 會使用專屬細表的既有五碼欄位

| 碼 | 業務欄位（另有案件編號、關鍵依據原文） |
|---|---|
| R03 | 先行申訴缺失類型（三類單選） |
| R04 | 申訴日期、評議日期、相隔日數 |
| R05 | 60日期限起算類型、金融服務業收受申訴日期、相對人回覆日期、申請人收受處理結果日期、評議中心收文日期、可確認相隔日數 |
| R07 | 前案終結情形、同一事件判斷基礎、本案新增／差異事項 |
| R08 | 既有程序類型、既有程序處理內容 |

R03三類與R08六類沿用規則，不新增分類。R07前案狀態五類單選，同一事件依據五項可多值、半形分號分隔且不重複。原來源已檢核的『無法判斷』不重新當成新錯誤。

R04採決定書實際使用的申訴日，評議提出日優先，沒有才用收文日；差值只QC，≥30或日期順序錯誤保留複核。R05回覆日不等於收受日；僅收受結果路徑且收受日與中心收文日完整才計算日數。合法缺載保持null，不替代、不推估、不以日期差改碼。

## 模型及驗證邊界

Ollama依每碼Codebook與完整判斷理由片段分任務回傳欄位及snippet ID；不把人工細表答案放進新案件模型輸入。每個任務的請求上下文超過30,000字元會保留待確認，不默默截斷。每任務最多兩次，已通過部分保留；單一背景工作有5400秒預算。每次原始回應、模型名稱、觀測digest、用量、時間與錯因保存在私有輸出，舊整張生成紀錄仍可回放。

引用由既有片段還原原文與頁碼／位置，不讓模型自行改寫引用。程式檢查欄位、enum、日期是否出現在指定引用、日期差、明顯無依據摘要數字及程序文字支持線索。`validation_status=structure_and_quote_checked`只代表結構與引文檢查，**不代表法律語意或摘要完全正確**；`semantic_adjudication=not_performed`，生成結果仍為needs_review。不能把候選當人工Gold或正式細表完成。

## API

與既有API共用資料根。共用後端權杖可排程；個人複核憑證只有此處唯讀權限，不授權重跑分類或排程。使用者身分不由請求自行代填。

| 方法 | 路徑 | 行為 |
|---|---|---|
| POST | `/api/v1/details/jobs` | 以已分類document_id建立／找回工作，202，不重分類 |
| GET | `/api/v1/details/jobs/{job_id}` | queued、running、needs_review、reference_only、preserved、failed與候選內容 |
| GET | `/api/v1/details/documents/{document_id}` | 此PDF版本最新工作，可指定version篩選分類版本 |
| GET | `/api/v1/details/jobs/{job_id}/exports/{r_code}.csv` | 指定不可變工作結果的各碼細表CSV |

```javascript
const response = await fetch('/api/v1/details/jobs', {
  method: 'POST',
  headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
  body: JSON.stringify({ document_id: documentId })
});
if (!response.ok) throw await response.json();
const job = await response.json();
// 輪詢GET /api/v1/details/jobs/{job.job_id}，queued/running時不宣稱已完成。
// 結束後讀result.items，各碼獨立顯示欄位、原文、qc_flags及既有人工狀態。
```

同文件、分類bytes、章節bytes、規則／人工來源及模型設定的排程冪等，不重複新增。明確需要重試時，再POST：

```json
{"document_id":"doc-實際64碼PDF雜湊","retry_of":"原已結束job_id"}
```

重試建立新工作及不可變結果，保留前次失敗／候選；同retry_of重送仍冪等。queued或running不能被當作重試父工作。來源排程後變動會failed並記明確錯因，必須重新檢視來源後新建工作。

CSV為UTF-8 BOM，各碼對應Sheet既有7／9／12／9／4欄（含原有管理欄）。新草稿標註／檢核為未完成、人員留白；既有人工來源狀態與人員原樣保存。未確認Case的案件編號留空，工作／PDF由檔名與X-Detail-Job-Id、X-Document-Id追溯；不假造Case ID。可能被Excel視為公式的文字匯出時加安全前綴，JSON保留原文字。

查詢不初始化資料庫。結果保存於`FOI_DATA_ROOT/api/details/jobs.sqlite3`，原分類JSON、人工快照及正式review DB不改。工作lease為2小時，接管後舊工作者不可覆寫新工作結果；服務中斷未完成的工作保留，lease到期可恢復。不是多機分散式協調系統。

## 命令列

```powershell
# 對既有分類排程，不重新解析或分類PDF。
.\.venv\Scripts\python.exe -m foi_details --data-root 'C:\FOI-data' --document-id 'doc-實際PDF雜湊'
# 執行一個queued工作；不指定--once則處理至佇列暫時清空。
.\.venv\Scripts\python.exe -m foi_details --data-root 'C:\FOI-data' --once
```

R01、R02、R06、R09 的程序欄位與情境以 [程式契約](../foi_details/contract.py) 及 [專案程序規則](../foi_details/procedure_rules.json) 為準。查詢、複核及有效 CSV 請見 [管理 API](detail-management-api.md)。

同一 PDF 有多個首頁案號時，工作查詢依主表案號展開未綁定的自動草稿，各碼 CSV 的「案件編號」也會各列一筆。同一碼的各列共用原文及 PDF，API 以 `case_id_source=shared_pdf_header` 標示案號來源。已封存的草稿、人工紀錄與 Case 複核狀態照舊。
