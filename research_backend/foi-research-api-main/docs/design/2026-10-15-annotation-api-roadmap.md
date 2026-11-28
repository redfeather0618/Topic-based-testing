# 標註統計 API 與後續查詢／對話規劃

2026-10-19 狀態：第一階段五碼統計與明細 API 已實作，現行契約見[串接教學](../annotations-api.md)。相似案件與對話階段仍為規劃。

日期：2026-10-15。狀態：設計草案；與爬蟲API共用服務，尚未實作。本文件補充同目錄 crawler-api-design，不改動原始標註資料。

## 分期與目的

第一版加入只讀標註統計及案件明細，讓前端製作儀表板與統計下鑽。後續階段先規劃相似案件查詢，再規劃對話收集事實與R code初步判定；此輪不呼叫模型、不建立向量。

使用者最新限制：只處理R03、R04、R05、R07、R08。R01、R02、R06、R09不做逐碼統計、詳細資料API、檢索規則匹配或對話判定；只保留原始資料，待標註規則完成再另案接入。未支援碼不出現在圖表中，也不回傳0造成已實作的誤解。

已確認的爬蟲API功能繼續保留。統計模組不必等待爬蟲任務完成，兩者有獨立來源和資料版本。

## 現有資料證據與計數邊界

依 output/fix-2026-10-15/snapshot.json（擷取完成時間2026-10-15T06:57:32.848Z）：主表91案；標註狀態已完成59案；同時標註及檢核已完成46案。這些是原表狀態計數，品質檢查排除後的API有效分母仍須於實作時驗證。此文件沒有宣稱重新讀取最新Google Sheets。

完整91案目前全為不受理。不能將此樣本中的不受理比例當成所有申請人的機率，也不能據此推算分類準確率。五碼歷史回放只有4項Case×規則可比較，與91、59、46屬不同計數口徑。

爬蟲 document_id 使用官方article ID；標註 document_id 使用整理後案號，case_id另有-C序號。不能直接用字串相等聯結。統計第一版保留各自識別；跨來源對照需明確驗證案號、文件類型與來源連結，不採模糊匹配。未對上時source_document_id=null。

## 資料來源與版本

推薦讀取已封存的標註快照及SHA-256；API不在每次請求直讀Google Sheets。替代方案是即時讀Sheets（更新快但不同圖表可能讀到不同版本），或另建可編輯資料庫（需額外同步與衝突處理）；第一版不採後兩者。

管理者用本機匯入命令指定新快照，驗證hash、表頭、唯一鍵、啟用五碼標籤、final_r_codes與五碼交集的一致性及五碼細表資格，產生不可變版本；驗證完成才原子切換目前版本。無效資料列隔離並回報，結構錯誤／重複鍵／hash錯誤拒絕整次匯入。原表不修改。不檢核或重新解釋四個暫緩碼。更新Google Sheets與匯出快照仍走既有流程，不假稱服務端已有Google帳戶授權。

每個回應包含 dataset_version（快照SHA-256）、source_captured_at、imported_at、filters、count_unit、eligible_count、excluded_count。可用dataset_version固定多張圖表同一版本；未知版本404。資料尚未匯入回503 annotation_dataset_unavailable，不回全零。

## API範圍

共用爬蟲API的token、CORS、錯誤封裝與OpenAPI；新增以下唯讀介面。

| API | 用途 |
|---|---|
| GET /api/v1/annotations/datasets/current | 目前版本、來源時間、列數、匯入品質摘要及可用篩選值 |
| GET /api/v1/annotations/stats/overview | 篩選後Case數、唯一文件數、標註／檢核狀態、程序結果 |
| GET /api/v1/annotations/stats/r-codes | 各碼YES／NO／UNCLEAR／空白、已知標籤分母、YES占比及細項檢核數 |
| GET /api/v1/annotations/stats/categories | 爭議類型或文件類型分布，group_by只允許明列兩種值 |
| GET /api/v1/annotations/cases | 統計下鑽與分頁清單 |
| GET /api/v1/annotations/cases/{case_id} | 個案主標籤、細項、證據原文、來源表列與完成狀態 |

共用篩選：dataset_version、cohort（annotated/reviewed/all，預設annotated）、case_number_year、document_type、dispute_category、r_code。cohort定義如下：

- annotated：主表標註狀態已完成，且通過主表統計必要品質檢查。
- reviewed：在annotated之上，主表檢核狀態也已完成；不宣稱所有細表已完成檢核。
- all：所有通過必要品質檢查的主表列，明示包含未完成資料，供探索用途。

主表必要品質檢查包含Case／文件鍵及case_count一致、啟用五碼標籤合法、final_r_codes與五碼交集等於五碼YES集合。case_result是歷史程序結果，只檢查欄位值合法，不因五碼皆NO便推論受理；案件可能另有暫緩碼原因。細表缺漏不偷偷改主表標籤：主表統計可保留，細項統計標為未知／不完整。未合法映射的欄位不猜值。

case_number_year僅表示案號年度，不是決定年度或爬取年度。缺少可靠日期時，不提供月趨勢或冒用案號年度。未建立跨來源對照前，不用爬蟲日期填標註日期。

## 統計契約

計數單位預設唯一case_id；唯一文件數另列。R碼為多標籤，同一Case可多次出現在不同R碼的YES數，但同碼同Case只計一次。r_code篩選表示該碼YES，前端回應明示已套用此條件。

每碼回yes_count、no_count、unclear_count、missing_count、eligible_case_count、known_label_count、yes_share_all、yes_share_known；known=YES+NO，share為0到1小數，零分母回null。不可默默丟掉UNCLEAR後仍標成全體占比。

細項另回positive_detail_count、evidence_present_count、detail_reviewed_count及review_status_unknown_count。detail_reviewed須主細表均標註／檢核已完成且細表資格、證據非空通過；不等於證據已被機器驗證真實。R08沒有細表檢核欄，review_status_unknown_count應明示，不能自動列已檢核。

只輸出啟用五碼的逐碼統計。每個統計回應附supported_r_codes與coverage="partial"；四個暫緩碼不回統計物件，對其r_code篩選回422 unsupported_r_code。來源缺值回unknown或null。overview仍可呈現符合cohort的全部案件數，另列supported_rule_positive_case_count（五碼任一YES的唯一Case數），避免誤認所有案件都已被五碼涵蓋。

清單回case_id、annotation_document_id、source_document_id、案號、類型、爭議類型、case_result、supported_r_labels、supported_positive_r_codes、annotation_status、review_status；碼欄位只含啟用五碼，不把它們命名為完整final_r_codes。明細只回五碼證據及細項，簡述保留原文、不推論暫緩碼。統計不回標註者姓名。page預設1，page_size預設20／上限100，case_id固定排序。相同篩選的清單total須等於統計eligible_count。

## 第二階段：相似案件（僅規劃）

先做結構化條件及文字檢索基線，再以人工相關性標註判斷是否需要語意向量。研究比較應保留同文件Case群組，避免同一文件片段同時落入查詢與評估資料。

候選接口POST /api/v1/similar-cases/search：query、filters、top_k、dataset_version；回case_id、排序分數、score_type、相似依據、證據段落與來源。第一階段可比較爭議類型、程序情境和日期事件；不同檢索方式的分數不得共用「機率」名稱。

使用者申請前資訊與歷史決定書結論分開：檢索命中後可以展示歷史結果，但不得用事後中心結論作新使用者輸入特徵。每個命中需可追溯原件；沒有足夠相似案例可以回空清單，不能強行選一案。

前置工作：確認可用文字範圍、原件對照、Case層級切分、索引版本、人工查詢及相關性評估。驗收看Recall@k／排序相關性與證據正確性，不拿現有回放4項一致當檢索品質。

## 第三階段：對話收集事實與R碼初篩（僅規劃）

流程：使用者描述→提出釐清問題→展示並請使用者確認結構化事實→呼叫五碼規則引擎→說明可能涉及的碼與缺少資訊。對話模型負責理解和提問，規則引擎負責已支援的結構化計算；相似案例提供參考證據，不直接決定R碼。

概念接口POST /api/v1/intake/sessions、POST /api/v1/intake/sessions/{id}/messages、GET /api/v1/intake/sessions/{id}/assessment。後續設計才凍結請求格式及儲存策略，此版不註冊成功的空端點。可先提供靜態契約範例供前端討論，明標planned。

事實紀錄須包含值、來源訊息、觀察時點、是否經使用者確認；日期區分申訴提出、業者收受、業者回覆、申請人收受及中心收文。未知不當False，不同時點不直接共用狀態。使用者更正事實後重新評估並更新版本。

回應按碼區分可能涉及／目前未符合／資料不足／有爭議／尚未支援，附理由、使用事實及下一個必要問題；不強迫選出唯一R碼、不將對話相似度當法律機率。R01/R02/R06/R09保持尚未支援，未被五碼阻擋也不代表一定受理。

前置工作：對話測試集、問題順序、衝突事實處理、現行規則及假日限制覆核、個資最小化、對話刪除與保留策略、模型與資料傳送目的地確認。第一版共用開發token不適合作為正式對話個別使用者的存取權限，對話功能上線前須獨立設計session授權。此輪不蒐集真實使用者對話，也不傳資料給模型服務。

## 第一版新增驗收

使用合成快照測試同文件多Case、多標籤、UNCLEAR、缺值、零分母、主細表檢核不同步、R08缺檢核欄、無效列排除與重複鍵拒絕。另確認暫緩碼不出現在逐碼結果、不接受其篩選，僅有暫緩碼原因的案件不被誤判受理。統計與清單分母需一致、不同dataset_version不可混算。封存91案作讀取回歸，但59／46是原始狀態基準，不能硬編碼當API答案。

爬蟲任務測試與統計測試可各自離線執行；既有五碼引擎及原始快照不修改。交付新增儀表板JSON範例、JavaScript查詢範例與統計欄位說明。
