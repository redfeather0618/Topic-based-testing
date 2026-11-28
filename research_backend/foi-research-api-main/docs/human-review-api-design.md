# 人工複核與R Code修正流程設計草案

狀態：**已確認設計，已完成本機實作；未發布與真實人工簽核**。日期：2026-11-17。檢查基準：`ef1b372287f436403790cafb999da644911c86cc`。

本文件保留規劃階段的設計內容；以下「提案／未來」字詞描述設計當時狀態。使用者已確認並授權實作，實際接法見[人工複核API](human-review-api.md)，驗收見[驗收紀錄](human-review-api-acceptance.md)。既有42份needs_review原樣保留，不修改Sheet或正式映射，未commit／push。

## 1. 建議採用的資料分層

1. **AutomaticResult：原始自動分類**。原JSON、R Code、疑義、原文證據、狀態與機器CSV完全保留，人工修正不覆寫。
2. **ReviewLedger：人工複核紀錄**。另存基準、自訂草稿版本、確認／撤銷事件、操作者、時間及理由。內容新增版本，不直接改掉舊版。
3. **ReviewedResult：查詢投影**。只有仍適用且已確認的人工版本可成為人工有效結果；草稿不生效。無有效人工結果時明示來源為automatic及複核狀態，不把它顯示成人工完成。

人工範圍固定為 `document_r_code_screening`，不是正式Case拆分／細表檢核／正式映射批准。仍以 `(document_id, classification_version)` 識別目標，再以原JSON bytes SHA綁定基準。同案號不同PDF SHA不合併，一份PDF多個案號也不自行建立C1等正式Case。

既有六個唯讀API及自動主表CSV維持原意，仍只讀AutomaticResult。人工結果由新的reviewed-results入口提供，避免現有組員不知情地換了統計或匯出來源。新視圖重用既有篩選／統計／CSV純函式，不建立另一個分類器。

## 2. 人員與部署邊界

- 沿用使用者先前指定的 **Chris** 作為預設複核者識別；不自動替Chris建立任何確認紀錄。新成員另由維護者明確授權，不從Sheet檢核者名稱推定權限。
- 現有共用Bearer只能提供存取，無法可靠識別每個人。建議保留舊token的read權限，人工寫入另用維護者明確綁定reviewer_id與角色的個人憑證；actor由伺服器認證取得，不接受請求自行填寫reviewer_id代簽。
- reviewer可建立／修訂／確認自己的工作，撤銷自己的確認；review_admin可在註明理由後撤銷他人的確認。read角色只能讀，不能寫。
- 個人複核憑證亦具read權限，可讀PDF與章節；舊讀取token仍可用，但不因此獲得寫入權限。未配置寫入授權時所有寫入拒絕，不預設將共用token當Chris。
- 憑證與角色綁定設定放在本機受控設定／秘密管理中，不上傳Git、不放事件、URL或日誌，也不要求貼到聊天。這是未來實作要求，現階段不產生新憑證。
- **建議人工複核集中在維護者的一台後端**。組員可各自爬資料，但各自電腦的複核DB不會自動同步；第一版不做跨機審核合併。
- 每份複核DB有持久review_store_id。搬機須一起帶原PDF、分類基準與複核DB，身分憑證在新機另配；DB不存綁定某台電腦的絕對路徑。

## 3. 建議流程

1. 從原needs_review或其他分類列表開啟文件，檢查PDF、完整判斷理由、機器碼、疑義與原文證據。
2. 建立複核工作：伺服器核對PDF SHA、分類版本及原結果SHA，保存原始JSON bytes與所用章節快照，不只是保存檔案位置。
3. 建立九碼草稿：可沿用原九碼投影作起點，但不因此宣稱已人審。保留多碼，修改需理由與原文支持；不足維持UNCLEAR並標unresolved。
4. 每次儲存建立新revision，舊版不能覆寫；回傳新ETag供下一次操作。
5. 複核者明確確認指定的最新revision。伺服器再次核對基準、權限、原檔、引用與九碼一致性，通過後才新增確認事件。
6. 有效查詢採用該人工revision，顯示人工／機器來源差異。原機器結果、原機器待確認及自動CSV不變。
7. 發現問題時用撤銷操作新增事件，停用指定確認；不刪紀錄。再修正須新增revision並重新確認，不讓舊確認自動復活。

**草稿與有效確認分開**：已確認rev1後新增rev2草稿，rev1仍是有效人工版本，直到rev2明確確認或rev1被撤銷。介面應顯示「有效rev1／修訂草稿rev2」，不能因為存草稿就暗中改掉有效結果。若認為rev1已不可信，應明確撤銷，而非期待草稿暗中停用它。

## 4. 狀態與有效結果

不用一個status混合機器、草稿與確認：

| 欄位 | 允許值／語意 |
|---|---|
| machine_status | 原classified／needs_review，永不回寫 |
| work_status | not_started、draft、unresolved；描述目前工作，不等於已確認 |
| confirmation_status | none、active、withdrawn；從事件投影 |
| baseline_status | current、stale、source_unavailable；目前原檔／結果是否仍能核對 |
| latest_revision_id | 最新工作版本，可尚未生效 |
| active_revision_id | 最新未被撤銷且基準仍適用的已確認版本，否則null |
| result_source | human或automatic，明示實際使用來源 |
| effective_usage_status | human_confirmed或review_required／automatic_unreviewed，不冒稱全部已人審 |

原42份Machine needs_review計數仍維持原JSON語意。新統計另列human_pending_count、active_confirmed_count、unresolved_count、stale_count等，不能以人工剩41覆蓋原機器42。

人工工作清單包含尚無有效確認的原機器待確認，以及主動建立的待處理／未解工作、撤銷後需重查及stale工作；有新修訂草稿但舊有效確認仍在者另列修訂中，不混為首次未複核。所有數量按PDF版本計算。

同PDF新分類器版本不自動沿用舊版確認。相同分類版本的JSON bytes被替換，即使案號或R Code相同，舊人工紀錄也標stale、不自動套用。需人工檢視差異、明確重綁基準並另建revision。JSON只換排版也不暗中放寬SHA驗證。

## 5. API規格提案

共10個端點。沿用JSON錯誤Envelope及Bearer，寫入新增角色控制。所有寫入要求Idempotency-Key；同鍵同內容回原結果，不重複產生revision／事件；同鍵不同內容409。除建立工作外，寫入要求If-Match，對應GET回傳的最新ETag。

| 方法／路徑（/api/v1/rcode為前綴） | 輸入與輸出重點 |
|---|---|
| GET /reviews/queue | 依machine_status、work_status、confirmation_status、baseline_status、人員、案號與碼篩選；分頁，回機器與人工計數 |
| POST /reviews | document_id、classification_version、base_result_sha256、初始備註；201，建立基準與草稿，回review_id／revision_id／ETag；不確認 |
| GET /reviews/{review_id} | 原始基準、工作版本、有效確認、機器／人工差異、原文及PDF連結、ETag |
| POST /reviews/{review_id}/revisions | 基準SHA、完整九碼、理由、證據、work_status=draft或unresolved；201，新增不可覆寫revision |
| POST /reviews/{review_id}/confirmations | 指定revision_id、基準SHA、全文複核聲明及確認備註；201，新增確認事件並更新有效投影 |
| POST /reviews/{review_id}/withdrawals | 指定confirmation_event_id及必填撤銷理由；201，新增撤銷事件，停用該確認 |
| GET /reviews/{review_id}/history | 按事件序號分頁查建立、修訂、確認、取代及撤銷歷史，包含可查的版本差異 |
| GET /reviewed-results | 機器／人工／有效結果並列的分頁集合；不替換原results |
| GET /reviewed-results/summary | 同一快照與條件下的來源、人工狀態、多碼及待處理統計 |
| GET /reviewed-results/exports/main.csv | 同一快照下的人工／機器有效結果24欄CSV，不覆寫既有CSV |

建立工作目標若已有同一stream回409並提供既有review_id，避免同文件多個有效工作互相競爭；同一工作可有多個revision。confirm只能確認最新工作revision，舊畫面不能確認已過時的草稿。新確認會原子地取代前一有效確認，但前一事件仍保留。

queue靜態路徑須在動態review_id路徑前註冊。前端不得自行提交actor／確認時間／event序號／final_r_codes；這些欄位均由伺服器取得或計算。

### 新的有效結果讀取契約

- 每列分組automatic_result、review、effective_result，不把原r_codes直接覆寫成另一來源而不標示。
- reviewed-results的r_code篩選依effective_result；另提供machine_status、work_status、confirmation_status、baseline_status、result_source=human或automatic。未指定result_source包含兩種，逐列標明。
- 預設分類版本仍為目前版，同案不同PDF或分類版本分開。原始六個端點的status／r_code及CSV行為完全不變。
- reviewed結果快照綁定機器快照、review_store_id及審核日誌已提交的head序號。列表、統計、CSV共用同一個複合快照；中途新確認只出現在新快照，舊快照不能混用新人工標籤。
- 原machine snapshot_id不能拿來冒充reviewed snapshot。期限、過期409與欄位驗證沿用既有機制，預設不把草稿帶進有效輸出。

## 6. 資料欄位與儲存

建議新DB：`FOI_DATA_ROOT/api/reviews/reviews.sqlite3`，與現有分類檔、人工快照FOI_ANNOTATION_ROOT分開。此路徑為未來提案，現在不建立。新讀取不因缺DB而自動初始化；未設定視為尚無人工紀錄，寫入仍必須有授權。

### ReviewBaseline（去重保存，新增後不覆寫）

| 欄位 | 型別／必填與來源 |
|---|---|
| baseline_id | UUID，伺服器產生 |
| document_id、pdf_sha256 | string，必填；來自已保存文件，必須相符 |
| classification_version | string，必填；原JSON版本 |
| base_result_sha256 | 64位hex，必填；原JSON原始bytes SHA，不是格式化重算後的替代值 |
| original_result_bytes | bytes，必填；保存完整原JSON供歷史查閱，不修改來源檔 |
| section_version、section_sha256、section_bytes | string／bytes，可空於草稿；確認需要可驗證原文定位，缺少不造值 |
| original_machine_status、original_r_codes、original_uncertain_codes、original_review_reasons | 原始資料；供展示與比對，不從Sheet推測 |
| captured_at | UTC datetime，伺服器觀測時間，不冒稱原分類時間 |
| rule_source_ref | 可空結構；若可確認則記規則來源版本／工作表／列／hash；缺少留空，不拿分類器版本冒充規則版本 |

### Review與Revision

| 欄位 | 型別／限制 |
|---|---|
| review_id、revision_id | UUID，伺服器產生；revision不可覆寫 |
| review_store_id | UUID，辨識權威複核DB，不能用不同本機DB序號宣稱同一歷史 |
| document_id、classification_version、baseline_id | 必填目標及基準；不按案號配對 |
| revision_number、parent_revision_id | 遞增integer／可空UUID；保留版本鏈 |
| review_scope | 固定document_r_code_screening，不代表Case完整簽核 |
| proposed_r_code_decisions | R01～R09完整九鍵，值YES／NO／UNCLEAR；不能只傳一碼而意外刪掉其他碼 |
| proposed_final_r_codes | 伺服器從YES衍生，不接受任意指定 |
| changes | 每碼記machine_decision、前一人工版本decision、新decision、必填修改理由及證據ID；before由伺服器算，不信任客戶端填值 |
| evidence | 原文引用陣列，見下節；總數建議最多30段，每段最多4000字元 |
| scope_notes | 可空文字；涉及不同申請人／請求或條件式理由時須明確保留原適用範圍，不產生正式Case ID |
| review_note、unresolved_reasons | 備註／未解原因；unresolved時原因必填，非空白，不能由系統代猜 |
| actor_id、created_at | 認證主體／UTC伺服器時間；不接受自填人名或時間 |
| review_policy_version | 流程與驗證政策版本；不是虛構的法條／細表規則版本 |

理由最多2000字、總備註最多4000字、請求體建議1MB上限；超限明確拒絕，不截斷原文。實作前在模型與OpenAPI固定限制。保留所有原始碼，不新增R10或未定版細分類。

### EvidenceAnchor

必填：evidence_id、document_id、pdf_sha256、section_version、section_sha256、page、start、end、quote、context_role。

- quote必須逐字存在於綁定原文範圍，頁碼／offset有效；引用同一PDF其他請求仍須人工核對適用範圍。
- offset沿用現有Python Unicode code point座標，不是JavaScript UTF-16長度；前端應使用伺服器原文段落座標或正確轉換。
- 多段證據各自存anchor，不能把省略號拼接或改寫的文字冒充連續原文。
- context_role可標current_basis、conditional_current_basis、prior_case_reference、statute_template；這是引用用途，不是R Code細分類。條件式必須有condition_note及適用範圍。
- 確認YES不能僅以一般法條模板或前案引用作唯一依據；需本案指向性證據。用途的法律語意仍由人審負責，系統只能驗證引用真實及必填條件，不宣稱已自動判斷法律正確性。
- 改為NO時須解釋原引用為何不適用，並有原文上下文或全文判斷理由已檢視的聲明；不強迫捏造「全文沒有」的引用。

### ReviewEvent（追加日誌）

欄位：event_id、review_id、aggregate_sequence、action、revision_id、confirmation_event_id、supersedes_event_id、actor_id、occurred_at、reason、idempotency_key、request_content_sha256、before_ref、after_ref、previous_event_sha256、event_sha256、schema_version。

action包含created、revision_saved、confirmed、withdrawn；新確認可引用被取代的確認。before／after以不可變版本參照，GET history可計算差異。不記錄明文權杖、Authorization、密碼或不必要個資。

基準、revision與event禁止應用程式UPDATE／DELETE；目前狀態可用可重建投影表保存。SQLite交易／約束維持一致，事件hash鏈及備份可協助偵測異常，但**不宣稱能抵抗擁有整個DB與主機權限的管理員篡改**。DB／原檔備份及驗證清單另按既有私人交接流程保存。

## 7. 確認與撤銷驗證

確認前至少檢查：

1. actor有該操作權限，review_scope及目標合法，未被停權。
2. If-Match符合目前aggregate ETag，revision是最新工作版本；不能由舊頁面覆蓋新修改。
3. 現在原JSON bytes hash、分類版本及PDF SHA與基準一致；章節來源與引用也一致。不能僅因案號相同就確認另一PDF。
4. 完整九碼、無非法碼或YES／NO／UNCLEAR矛盾，final codes由YES計算，多碼不漏。
5. 此階段確認完成要求九碼均有明確YES／NO，且不受理至少一碼YES；仍有UNCLEAR就保存unresolved，不強制選碼湊完成。
6. 修改有理由、YES有本案證據、引用存在且對應正確頁碼／範圍，複核者明確聲明已檢視完整判斷理由。
7. 未定版細則不得補造；僅能依已確認Screening規則及本案明確原文處理。不確定時留unresolved。

若複核認為根本不是不受理文件、需要拆Case或調整案號／正式映射，第一版先記unresolved及原因，不能把九碼全部NO當成已完成。這些其他資料修正另案設計。

撤銷要求：指定目前有效confirmation_event_id、必填理由、If-Match與適當權限。撤銷不需原PDF仍可讀，不能因缺檔而阻止停用舊確認；但會保留撤銷時的來源狀態。再次確認需要新revision，不重啟舊事件。

確認採固定鎖順序：既有同PDF鎖，再開複核DB交易；於交易內重新比對工作序號與觀測基準、原子新增事件及有效投影。外部程式若不遵守鎖，無法讓檔案系統與SQLite形成真正分散式交易；有效視圖必須持續比對基準，異常標stale而非悄悄套用。

## 8. 有效查詢與CSV

- 自動原始r_codes、uncertain_codes、status與human_review_status不改寫。新視圖另外給review狀態、有效revision及result_source。
- 只有active且baseline current的已確認revision提供human結果。無有效人工確認時回automatic並明示未人審；撤銷／stale後也標review_required，不能顯示舊人工修正仍有效。
- 新list／summary／CSV使用同一複合快照與完整條件，分頁不影響統計／匯出。
- **reviewed CSV仍維持主表24欄**，但由新下載路徑取得，不能覆寫舊自動CSV。碼欄採有效結果；review_note逐列載明來源human或automatic、人工版本、確認事件、複核者、基準SHA與未解狀態。
- 原Case欄位與人工完成欄位維持原草稿限制，不因「文件RCode已確認」冒稱整個Case／細表已完成；人員及該範圍確認資訊寫在review_note與專用JSON，不回寫原Sheet人員欄。
- 預設新有效視圖含human及automatic，比例及筆數分開；下游只要人工確認資料時必須用result_source=human，同條件下載也只含human。混合CSV不能當成全量人工Gold。
- 不自動用人工修正訓練模型、不把修正立即變成新規則或人工Gold；是否納入未來評估集另經人工授權與版本管理。

## 9. 錯誤契約

沿用 `{ "error": { "code": "...", "message": "...", "details": {} } }`，不回傳憑證及本機絕對路徑。

| HTTP | 狀況 |
|---|---|
| 401 | 憑證缺少或無效 |
| 403 | 只有read、寫入未配置／停用、無權撤銷他人確認 |
| 404 | 文件、分類版本、review或revision不存在 |
| 409 | 原分類／PDF／章節基準已變、確認對象不是最新版本、確認已被撤銷／取代、同冪等鍵不同內容 |
| 412 | If-Match與目前ETag不符，需重新載入，不可最後寫入者覆蓋 |
| 428 | 必要的If-Match未提供 |
| 413 | 請求體超過上限 |
| 422 | 非法碼、缺理由、錯引、九碼不完整、仍有UNCLEAR卻要求完成，或自填actor／時間等禁止欄位 |
| 503 | 複核DB、原始基準或必要來源暫不可讀；不可默默當成無人工資料或已確認 |

撤銷可在來源不可用時執行，與確認需要可核對原檔不同。全新未配置複核DB可正常顯示尚無人工紀錄；已存在但損毀／無法讀取的DB必須回503，不能假裝所有人都沒複核。

## 10. 驗收方式

| 測試 | 必須結果 |
|---|---|
| 初始資料保全 | 不自動建立42份草稿或批准；原42份ID、碼、疑義、理由及狀態逐筆不變 |
| 確認原判正確 | 新增人工確認事件，原JSON／CSV不變；新view可查human來源 |
| 修改單碼／多碼 | 九碼完整保存，未改的其他碼不漏；前後差異、理由及證據可追溯 |
| 草稿不生效 | 保存新草稿不覆蓋舊有效確認，前端同時看到有效版本與工作版本 |
| 有疑義 | UNCLEAR／資料不足只能留unresolved，不能自動批准或強NO |
| 引用 | 不存在原文、錯頁、錯offset、另一文件SHA、拼接改寫引用拒絕；同PDF不同請求人範圍人工明示 |
| 身分 | 共用讀取token寫入403，不能靠body填Chris冒充；新增人員需授權 |
| 併發 | 兩人／兩分頁改同版本，後到舊ETag回412，不覆蓋前一版 |
| 冪等性 | 相同key及內容只產生一次revision／確認；異內容409，交易失敗不留半套有效投影 |
| 撤銷 | 新事件保留舊確認；新有效查詢不再採舊人工值，原機器與歷史仍可查；缺PDF仍能撤銷 |
| 分類更新 | 新分類版本不自動承襲舊確認；同版本JSON換bytes則stale，需明確重綁 |
| 快照一致 | 人工確認前後的舊快照仍一致，新快照才改結果；列表／統計／CSV同條件相符 |
| 匯出 | 新reviewed CSV24欄、每列標來源，不偽造Case完成；舊兩份CSV及原六API行為不變 |
| 移機 | 搬原檔、基準與複核DB後仍可按SHA查歷史，不依賴舊絕對路徑；憑證不隨資料包分享 |
| 損毀與備份 | DB不可靠時回503、不假裝無紀錄；可由不可變事件重建投影並核對hash鏈 |
| 回歸 | 舊290項現行及297項舊引擎測試保持相容，新增流程測試另計 |

開發測試先用明確標示的合成身分與隔離副本，不以test-reviewer代替Chris的真實確認。真實第一筆批准必須由授權複核者在介面核對後操作；不得為了宣稱驗收通過替42份批次簽核。

## 11. 確認前需要知道的設計選擇

建議第一版採本方案：人工資料獨立追加保存、維護者集中複核、個人寫入憑證綁定Chris；舊六API與自動CSV維持原狀，新reviewed入口明示人工／機器來源。先不做Case拆分、細表、跨機合併、批次自動批准或模型訓練。

目前只是設計文件，不建立任何review記錄。請確認整體流程及新有效結果／24欄CSV的分流方式後，再制定實作計畫與開始開發。
