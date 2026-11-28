# 分類結果唯讀管理API設計草案

狀態：**設計已核准，實作及本機實際HTTP驗收完成**。日期：2026-11-17。檢查基準：`e8d0dc57232bd14bee45c2e7e07a5148e13d39be`。

本次核准範圍為查詢、篩選、統計、CSV下載及待確認清單。沿用既有分類JSON、來源metadata、章節及文件索引，不重新分類、不修改Sheet、人工資料或正式Case映射，不增加人工批准／撤銷功能。規格已完成本機實作，正式接法見[唯讀API教學](readonly-results-api.md)。

## 1. 資料單位與既有功能重用

- **一列代表一個PDF bytes版本，在一個分類器版本下的結果**。主鍵為 `(document_id, classification_version)`；document_id仍是doc-加完整SHA-256，不以案號或Case ID作主鍵。
- 同SHA的多個檔案位置或來源記錄只算一列；同案號不同SHA保留多列。不把一份PDF自動拆成正式Case。
- 第一版固定一個查詢版本，預設 `foi_rcode.core.VERSION`；可明確指定已保存版本，不把不同分類版本混算。版本不存在回404；全新資料根的目前版本無資料時回空集合，不建立資料檔。
- 唯讀管理集合包含已保存的classified及needs_review；out_of_scope保留原檔及既有明細查詢，但不進不受理列表／CSV，另回報排除數。未知文件類型的needs_review不能被悄悄濾掉。
- 既有 `/api/v1/documents` 仍是官方record_id目錄，不能當成機器分類列表。沒有分類JSON的評議決定書沿用原目錄及原檔API，不算R Code分類陰性案例。
- 重用 `load_result` 做結果識別驗證，重用CSV的HEADERS、build_row、header_from_sections等純讀取／格式化邏輯，不呼叫會寫檔的export_all。來源讀取沿用source_files；來源關聯只採精確PDF SHA。
- 不另建分類真相資料庫。先採共用的記憶體查詢快照；新GET端點不重建文件索引、不寫SQLite或CSV、不改既有自動匯出行為。SQLite若需讀取，以mode=ro開啟；缺少索引回unknown，不偷偷建立。

目前維護者資料根的已核對基準：3173份結果JSON，其中3129 classified、42 needs_review、2 out_of_scope。因此本階段預設管理集合為**3171個PDF版本、待確認42個**，不是3171個正式Case。新組員資料根按實際資料計算，不硬編這些數字。

## 2. 新增端點（已完成本機實作）

全部使用既有Bearer驗證與錯誤Envelope；不新增POST／PATCH／DELETE。路徑避免與既有 `/results/{document_id}` 衝突。

| 方法與路徑 | 目的 | 回應 |
|---|---|---|
| GET /api/v1/rcode/results | 分頁分類列表 | ResultPage |
| GET /api/v1/rcode/summary | 相同條件的統計 | ResultSummary |
| GET /api/v1/rcode/filter-options | 可用篩選值與筆數 | FilterOptions |
| GET /api/v1/rcode/review-queue | 分頁待確認列表 | ResultPage，固定needs_review |
| GET /api/v1/rcode/exports/main.csv | 下載全部符合條件結果 | 24欄UTF-8 BOM CSV |
| GET /api/v1/rcode/exports/review.csv | 下載符合條件的待確認 | 同24欄CSV，固定needs_review |

單份分類、章節、PDF資訊及下載沿用既有端點：

- GET /api/v1/rcode/results/{document_id}?version=...
- GET /api/v1/rcode/sections/{document_id}
- GET /api/v1/rcode/documents/{document_id}
- GET /api/v1/rcode/documents/{document_id}/pdf，下載加download=true。

## 3. 共用篩選契約

同一套篩選器供六個端點使用；不同欄位之間採AND。未列出的參數回422，不靜默忽略。

| 參數 | 型別／限制 | 語意 |
|---|---|---|
| version | string，可省；沿用既有版本格式限制 | 每次只選一版；未給snapshot_id時預設目前版 |
| snapshot_id | rs-加64位小寫hex，可省；伺服器產生的不透明ID | 沿用同一資料快照；不是使用者任意檔案路徑 |
| document_id | doc-加64位小寫hex，可省 | 精確PDF版本 |
| case_number | string，最多200字，可省 | 接受114-5638或114年評字第005638號，明確格式正規化後精確比對PDF案號陣列；不做相似度配對 |
| case_year | integer，1～999，可省 | PDF首頁案號年度；多案號任一符合即納入，不使用資料夾年度 |
| date_from、date_to | ISO date，可單獨給一端 | 官方決定日期的含首尾區間；兩端都有時起日不得晚於迄日 |
| dispute_category | string，最多200字，可省 | 精確比對已確認的單一來源爭議類型 |
| status | classified或needs_review，可省 | 未給時包含兩種，與人工完成狀態無關 |
| r_code | 可重複的R01～R09，去重後最多9個 | 只比對既有r_codes，即明確YES；例r_code=R03&r_code=R08 |
| uncertain_code | 可重複的R01～R09，最多9個 | 只比對原始uncertain_codes，不能把它當YES |
| code_match | any或all，預設any | 分別套用在r_code群組與uncertain_code群組；兩群組之間仍為AND |
| review_reason | string，最多80字，可省 | 既有review_reasons代碼精確比對；不另產生新複核理由，合法但未知值回空集合 |
| sort_by | document_id或decision_date，預設document_id | 穩定排序，不提供不存在的分類時間排序 |
| sort_order | asc或desc，預設asc | 日期未知／衝突一律放最後；同值再依document_id升冪 |
| page | integer，至少1，預設1 | 僅列表與待確認列表接受 |
| page_size | integer，1～100，預設20 | 僅列表與待確認列表接受 |

統計、選項及下載不接受page／page_size，下載套用完整篩選結果，不能只下載畫面當頁。待確認兩個端點固定status=needs_review；若另傳classified則422，不暗中改掉條件。

case_number是檢索，不建立映射。格式無法明確正規化回422；無可靠首頁案號的文件仍可按document_id、代碼與狀態查詢。此處日期可以跨年度，因為查的是既有集合，與爬蟲單一民國年度的建立任務限制不同。

沒有metadata目錄也沒有來源登錄的全新根視為尚無來源，不當成來源載入故障；不為查詢而建立目錄。

日期與爭議類型只使用來源metadata中**同SHA**且值一致的資料。無來源／缺日期／多個衝突日期不推測：不符合日期篩選，並提供資料品質資訊。多個來源爭議類型衝突也不擅自選一個。來源載入失敗與真正沒有對照分開處理，見錯誤章節。

## 4. 一致快照與回應Envelope

建議流程：列表首次請求不帶snapshot_id，取得快照；前端把回傳snapshot_id、version及同一組篩選條件傳給統計、選項與下載。翻頁也沿用該snapshot_id。

- snapshot_id識別完整的單版本資料集合，獨立於篩選條件；同快照可改篩選，但列表／統計／下載欲一致時必須傳相同條件。
- 建立時讀取分類JSON、metadata、CSV需要的章節標題與唯讀位置索引。用來源內容摘要建立識別，讀取前後檢查來源集合是否改變；最多重試兩次，仍不穩定回503，不交付混合資料。
- 快照保存列表欄位及CSV列所需內容，不只保存檔名。下載不能臨時改讀另一個時點的自動產生CSV。
- 採單程序記憶體快取，目標保留15分鐘，並限制快照數／記憶體；重啟、過期或淘汰回409 snapshot_expired，前端重新查列表。不能靜默換新快照。
- snapshot_id已帶版本；若省略version沿用快照版本，若明給不同版本回409 snapshot_version_mismatch。
- 快照不覆寫分類，爬蟲新增結果只會出現在新的快照。原檔可用性可能隨實際磁碟改變，下載端點仍按SHA驗證，不因舊快照繞過驗證。

ResultPage欄位：

| 欄位 | 型別 | 說明 |
|---|---|---|
| snapshot_id、classification_version | string | 快照及選取版本 |
| snapshot_created_at、snapshot_expires_at | UTC ISO datetime | 查詢快照時間，不是分類時間 |
| count_unit | 固定pdf_version | 避免誤認Case數 |
| applied_filters | object | 正規化且實際採用的條件，不含頁碼 |
| total、page、page_size | integer | total是完整篩選筆數，不是當頁筆數；超出頁數回空items |
| items | ResultListItem陣列 | 不內嵌整份PDF或全部原文證據 |
| warnings | object陣列 | code、中文message及受影響數，不洩漏絕對路徑 |
| dataset_totals | object | 未套篩選的stored_results、eligible_results、excluded_out_of_scope；與total分開 |

## 5. ResultListItem資料欄位

| 欄位 | 型別／空值 | 來源及限制 |
|---|---|---|
| document_id、pdf_sha256 | string，必有 | 驗證過的分類JSON；兩者必須相符 |
| classification_version | string，必有 | 原JSON.version，不另造規則或模型版本 |
| status | classified或needs_review | 保留原狀，不以日期或缺檔警示改寫 |
| case_numbers | string[]，可空 | PDF首頁解析出的標準案號，保留多案號 |
| analysis_case_number | string或null | 只有一個案號時提供，否則null |
| case_years | integer[]，可空 | 從已解析案號取得並去重，不採資料夾年 |
| original_case_no | string或null | 既有章節header及CSV相同原文擷取；不足則null，不拿官方案號補值 |
| document_type | inadmissible或null | 沿用既有CSV文件類型判定；未知保留null，不假造確定類型 |
| r_codes、uncertain_codes | R01～R09陣列 | 原樣保留；互斥及允許碼需驗證 |
| r_code_decisions | 九碼對YES／NO／UNCLEAR | 重用CSV build_row語意；needs_review未確認的缺碼仍是UNCLEAR，不強行NO |
| review_reasons | string[] | 既有原始理由代碼，唯讀呈現 |
| human_review_status | string或null | 原值，例如not_performed；缺少時不補簽 |
| effective_case_mapping | boolean或null | 原值；不建立或恢復映射，缺值不自動填true／false |
| page_count | integer或null | 既有JSON，缺少不重新解析整份PDF補值 |
| decision_date | ISO date或null | 來源紀錄同SHA且有效日期只有一個時提供 |
| decision_date_status | known、missing、conflicting、unavailable | 缺資料與來源讀取故障分開 |
| dispute_category | string或null | 同SHA唯一標籤，衝突或不足不選值 |
| dispute_category_status | 同上四種 | 不由資料夾名稱猜值 |
| source_match_status | matched_by_sha256、unmatched、source_unavailable | 不按案號模糊建立關係 |
| source_records | object[]，可空 | 去重後record_id、官方案號、決定日期原文／解析值、爭議類型與官方PDF URL；不回傳本機路徑 |
| pdf_location_status | indexed、missing_index、unavailable_index | 只表示唯讀索引有無位置，不宣稱已重驗每份PDF bytes |
| result_url、sections_url、pdf_info_url、pdf_url | string | 既有路徑；result_url帶明確version |
| data_warnings | object[] | 顯示metadata／原文標題不足等問題，不塞入原分類review_reasons |

注意：uncertain_codes是原始明列的疑義碼；needs_review時其餘未確認碼也可能在r_code_decisions中是UNCLEAR。因此uncertain_code篩選與統計只計原始uncertain_codes，不把全部UNCLEAR欄都算成模型曾指出的疑義。

官方PDF URL只代表來源記錄，現在下載的官方版本可能不同；不得拿它替代指定SHA的本機原檔。

既有JSON沒有processed_at等分類時間欄位。第一版不提供分類時間欄位／篩選，不用檔案mtime、資料夾年度、爬蟲時間或快照時間冒充。

## 6. 統計與篩選選項

ResultSummary沿用snapshot及applied_filters，統計針對完整篩選集合，不只當頁：

- total_documents、classified、needs_review。
- single_code_documents、multi_code_documents、no_confirmed_code_documents：以r_codes長度1、至少2、0區分，三者相加等於total_documents。
- explicit_uncertain_documents：uncertain_codes非空的文件數，可與上述分類重疊。
- by_r_code：固定R01～R09各一筆，confirmed_documents按r_codes、explicit_uncertain_documents按uncertain_codes分開計數。
- by_case_year及by_review_reason：同一文件在同一年／理由只算一次；多案號跨年、多個理由會跨組重複，組合計不保證等於文件總數。
- decision_date_missing／conflicting、source_unmatched等品質計數，獨立於分類狀態。

R Code是多標籤，逐碼數量相加可以超過total_documents。若提供比例，分母用同一篩選集合的total_documents，為0時比例null、不除零，也不宣稱各碼比例相加為100%。

FilterOptions提供available_versions，以及套用目前全部條件後的case_years、dispute_categories、status、R Code及review_reason選項與數量。第一版不做「忽略本欄條件」的特殊facet計數；R Code／狀態固定允許值可保留0筆選項。版本清單屬資料集層級，不受其他欄位條件影響。理由中文顯示可用固定說明對照，未知代碼顯示原文，不能由LLM補解釋。

## 7. CSV下載

- 維持 `case-screening-24-v1` 的24欄名稱、順序、中英文換行、UTF-8 BOM與標準CSV引號；重用既有格式化規則。
- CSV的document_id欄仍是人工主表規格的年度案號，不改成API SHA識別碼。API文件ID與SHA仍在review_note中，不加第25欄。
- Case數量、Case ID、請求範圍、Case結果、人工姓名及其他未完成欄位繼續留空；標註／檢核狀態維持現有機器草稿語意，不代簽。
- main.csv下載完整符合條件的管理集合；review.csv額外固定needs_review。零筆結果仍回200、24欄表頭，不回不存在或混入受理文件。
- 同快照、相同篩選條件下，下載資料列數等於列表total及統計total_documents；review.csv應與review-queue或status=needs_review的一般列表比較，不與全列表直接比；多頁資料不能遺漏或重複。
- 不覆寫資料根既有主表.csv／待確認.csv，不觸發重新分類、不自動寫回Sheet。既有自動匯出檔繼續由原流程管理。
- Content-Type為text/csv; charset=utf-8；Content-Disposition為attachment，使用固定安全檔名。另回X-Snapshot-Id、X-Classification-Version、X-Result-Count，CORS開放前端讀取。
- 所有端點仍需Bearer，回應不含token或絕對路徑；建議Cache-Control: no-store。這裡的readonly是對既有資料唯讀，允許在記憶體產生下載內容。

## 8. 錯誤及資料不足

沿用 `{ "error": { "code": "...", "message": "...", "details": {} } }`。

| 狀況 | 處理 |
|---|---|
| 無效／缺少權杖 | 401，沿用既有機制 |
| 參數、代碼、日期、頁碼格式錯誤 | 422；不忽略錯字或非法碼 |
| 指定的歷史分類版本不存在 | 404 classification_version_not_found |
| 快照過期、重啟遺失或被淘汰 | 409 snapshot_expired，不偷偷改用新資料 |
| 快照與指定版本不符 | 409 snapshot_version_mismatch |
| 來源持續變動無法建穩定快照 | 503 snapshot_build_busy，前端稍後重試 |
| 分類JSON損毀、ID／版本不符或非法碼 | 503 result_index_unavailable，不默默跳過造成統計失真，也不自動改檔 |
| metadata讀取失敗 | 不涉及來源欄位的JSON查詢可降級回傳並明確warnings；涉及日期／爭議類型篩選、來源篩選選項或需來源欄位的CSV下載回503 source_metadata_unavailable，不假裝0筆或來源齊全 |
| 完整metadata中確實無同SHA對照 | 原欄位null／unmatched，分類仍保留；來源篩選不匹配，無來源篩選時仍能下載原草稿 |
| 文件索引缺少／無法讀取 | list標示missing_index／unavailable_index，保留分類；PDF下載仍由既有API回404／409等實際結果 |

metadata衝突、缺檔或來源不足只新增查詢視圖的資料品質提示；不改原JSON、原review_reasons或status，不把原42份待確認擅自減少，也不把這些提示當成已批准結論。

## 9. 驗收標準

| 測試 | 必須結果 |
|---|---|
| 既有資料基準（隔離副本） | 3173份保存結果、預設列表3171、classified3129、待確認42、排除2，數字來自讀取而非硬編 |
| 待確認保全 | 42份ID、SHA、原碼、疑義碼、理由與人工狀態逐筆一致；不是只比總數 |
| 列表／統計／匯出 | 同snapshot與篩選下筆數一致；逐頁合併與CSV按document_id／review_note中的SHA對照相同，不靠案號去重 |
| 多碼及疑義 | R03+R08可同時保留；any／all不同；明確YES與原uncertain_codes不混算；逐碼合計可大於文件數 |
| 日期與案號 | 114年案號放roc115仍按114篩選；無日期／衝突日期不推算；多案號與前導零按既有資料明確處理 |
| 來源關聯 | 只按精確SHA；同案不同bytes分開；同SHA多位置不重複計數；缺metadata不猜案號對照 |
| out_of_scope／未分類受理 | 不加入不受理主表；原檔及既有官方目錄仍可用 |
| CSV相容 | 無篩選且採預設排序時與既有24欄匯出內容／順序及草稿欄位語意一致；有篩選只取相同快照子集；不增加人工值 |
| 空資料根／空結果 | 列表及統計為0，CSV只有表頭；不建分類或文件索引資料庫 |
| 並行新增資料 | 新爬蟲增加結果時舊snapshot仍維持一致；新snapshot才出現新增資料；過期409需明確刷新 |
| 壞資料及非法請求 | 不回成功且偷偷少算；401／404／409／422／503符合契約，不洩漏路徑或token |
| 唯讀與相容性 | 原PDF、分類JSON、CSV、人工快照與正式映射檔案雜湊不變；既有API及測試保持相容 |

契約及合成測試驗證參數／並行／錯誤分支，既有真實分類副本驗證42份與CSV內容保全；不把這些測試當成新的人工準確率或模型訓練成果。實作階段不需要重新爬取。

## 10. 核准規劃與實作配置

- foi_rcode/result_query.py：唯讀快照、來源合併、共用篩選及排序。
- foi_rcode/result_models.py：列表、統計、參數與資料品質欄位模型。
- foi_rcode/result_routes.py：六個新GET端點。
- foi_rcode/result_download.py：從快照產生24欄CSV回應。
- foi_storage/documents.py：本次未修改；新查詢模組以mode=ro讀取位置，不呼叫會建立資料庫的既有helper。
- foi_rcode/routes.py／foi_api/app.py：僅必要的router整合及CORS回應標頭，不改既有端點契約。
- tests/rcode/：唯讀查詢、篩選、快照一致、CSV及相容性測試。
- docs/frontend-contract.md、docs/reference/openapi.json：實作後才同步正式介面。

實作直接共用既有CSV純函式，csv_export.py與舊CLI／自動匯出行為未改。另於integration.load_result加入內部已捕捉bytes的唯讀途徑，原公開API契約不變。實際檔案與驗收見[驗收報告](readonly-results-acceptance.md)。

## 11. 已確認的設計選擇

1. 採PDF雜湊版本為計數單位，版本一次選一個；不把結果當正式Case數。
2. 列表、統計與CSV採同一快照；日期只用可靠官方決定日期，來源不足保留unknown，不猜值。
3. 首版六個端點全部唯讀，CSV維持24欄；待確認只沿用原needs_review，不加入人工修改或批准功能。

以上設計已獲授權並完成本機實作；正式資料、Sheet及正式映射未變，既有公開端點契約保留，發布版本以Git提交紀錄為準。
