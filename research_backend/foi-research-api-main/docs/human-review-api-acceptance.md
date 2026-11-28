# 人工複核與分類修正API驗收

日期：2026-11-17。基準main：`ef1b372287f436403790cafb999da644911c86cc`。結果：**本機實作、隔離流程及實際HTTP驗收通過；本次已獲授權版本交付，未執行真實人工簽核。**

## 完成內容

新增十個端點，見[中文API操作與前端範例](human-review-api.md)。原機器分類不覆寫；另用追加帳本保存原JSON／章節bytes、各次完整九碼修訂、差異理由、原文引用、認證身分與確認／撤銷事件。有效查詢只套用仍適用的人工確認，其他資料清楚標為automatic。

草稿不提前生效；有有效確認後的新草稿獨立分組。來源改變會停用有效版本，保留confirmation_revision_id歷史。撤銷不要求PDF仍可讀，重新確認須新增revision。個人複核憑證不能重跑分類，也不能修訂／確認他人的工作；管理員可附理由撤銷他人確認。

## 變更檔案

| 檔案 | 原因 |
|---|---|
| foi_rcode/review_models.py | 寫入限制、九碼及引用、有效查詢與OpenAPI回應模型 |
| foi_rcode/review_auth.py | 啟動時綁定個人憑證、複核者及角色，預設無寫入者 |
| foi_rcode/review_store.py | 獨立SQLite追加帳本、交易、基準核對、引用驗證、冪等性及確認／撤銷 |
| foi_rcode/review_query.py | 原始／有效結果並列、複合快照、狀態分組及篩選 |
| foi_rcode/review_routes.py | 十個新端點、ETag、大小限制及CSV |
| foi_api/app.py | 新路由、個人唯讀權限、CORS標頭 |
| foi_rcode/routes.py | 原單筆GET新增精確結果／章節SHA標頭，分類POST維持原寫入權限 |
| tests/rcode/test_human_reviews.py | 32項隔離複核回歸 |
| .env.example、README.md、docs/api-operations.md、docs/frontend-contract.md | 中文設定與文件入口 |
| docs/reference/openapi.json | 最新路由、請求及回應契約 |
| docs/human-review-api.md、docs/human-review-api-design.md、本文件 | 接法、設計狀態與驗收紀錄 |
| docs/superpowers/plans/2026-11-17-human-review-api.md | 本次實作步驟及決策紀錄 |

沒有建立正式複核資料庫、修改分類結果、重新分類、修改PDF、Sheet、人工標註快照或正式映射。

## 測試指令及實際結果

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -X utf8 -B -m pytest -q -p no:cacheprovider
# 322 passed in 15.16s（含32項新增複核測試）

$env:PYTHONPATH='screening/src'
.\.venv\Scripts\python.exe -X utf8 -B -m pytest screening/tests -o addopts='' -q -p no:cacheprovider
# 297 passed in 1.65s
```

確認／撤銷、同鍵重送、舊ETag、非擁有人操作、偽造身分、原文錯引、條件式範圍不足、YES缺本案依據、UNCLEAR、來源失效／重綁、資料庫損毀／遺失、初始化失敗復原、搬移、草稿不生效、舊快照保留及CSV一致性均在隔離合成資料驗證。沒有使用Chris或真實案件代簽。

獨立程式審查指出的四項問題均已處理：工作所有權、檢視基準SHA綁定、個人憑證誤取得分類權限、重複建立工作缺既有review_id。新增測試先重現再修正；原六個唯讀API回歸通過。

## 既有真實資料唯讀核對

以ASGI TestClient直接呼叫最新應用程式，不是常駐HTTP服務重啟驗收：

- 原機器待確認：**42份**；未替任何一份建立人工紀錄或批准。
- 新有效列表：**3,171個PDF版本**，人工有效確認0、人工待辦42。
- 同快照summary、queue與CSV一致；CSV **3,171資料列、24欄**。
- 核對先前保護清單的**35,004個檔案SHA-256全部不變**。
- `FOI_DATA_ROOT/api/reviews`未在正式資料根建立，GET沒有初始化DB。
- 驗收證據：本機`output/runs/human-review-api-20261117/readonly-verification.json`，不隨Git發布。

## 使用限制與後續操作

1. 維護者本機API已依本次後續授權重啟，並完成下列實際HTTP驗收；其他部署仍需自行重啟。
2. 正式寫入預設停用。維護者明確配置個人憑證後，由Chris本人在介面核對並操作；這與本次隔離程式測試是兩件事。
3. 原42份待確認維持原狀，不自動清空、不把人工修正回灌模型或Sheet。
4. 第一版是文件R Code範圍，不做正式Case拆分／細表簽核、工作轉派、跨機帳本合併或模型訓練。
5. 新reviewed CSV保留24欄，但與原自動CSV分開；下游只收人工結果時明確篩選result_source=human。
6. 私人備份需額外包含新複核DB與來源；既有資料包工具未宣稱包含本次新增帳本。主機管理員仍可重造整份DB，hash鏈不被描述成不可攻破。

提交前驗收已完成；使用者隨後授權將本次程式、測試與中文文件交付main，資料與憑證不納入版本。


## 收尾：重啟後實際HTTP驗收（2026-11-17）

**PASS。** 已先確認無排隊／執行中爬蟲任務，再重啟`http://127.0.0.1:8000`。服務保留原DPAPI共用權杖，不輸出秘密。正式個人複核寫入設定仍為空，不將共用讀取權杖當作Chris。

本次透過urllib實際TCP HTTP請求，不是ASGI TestClient：

- 正式服務OpenAPI含10個新複核／有效結果端點；原六個唯讀端點亦成功回應。
- 正式有效列表、summary、queue及CSV一致：3,171個PDF版本、42份人工待辦、0份人工確認；CSV含3,171資料列及24欄。
- 共用讀取權杖嘗試複核寫入正確回403，沒有建立正式複核帳本。
- 另啟隔離HTTP服務，建立有效合成PDF與`synthetic-http-reviewer`身分，實測建立工作、完整九碼草稿、冪等重送、確認、撤銷及歷史查詢。
- 草稿階段仍採automatic；確認後採human且CSV／summary／列表同碼；撤銷後新快照回automatic，舊快照保留當時結果。歷史為created、revision_saved、confirmed、withdrawn，沒有重複事件。
- 隔離原PDF下載bytes及SHA相符，合成原機器JSON不變；隔離服務測完已關閉。
- 真實來源保護清單35,004檔在測試前後均核對SHA，全部未變；正式42份待確認保持42，未代簽、未改Sheet或正式映射。
- 本機證據：`output/runs/human-review-live-20261117/verification.json`；驗收腳本與隔離資料留在同一Git忽略目錄，不隨Git發布。腳本不保存真實或測試權杖。

正式API保持運行。此次沒有改功能程式、commit或push。人工複核API的本機服務收尾完成；真實案件仍需授權人員日後自行操作，不把隔離驗收當成真實批准。

## 提交前回歸複驗

本次交付前再次執行：現行322項通過（15.71秒）、保留舊規則引擎297項通過（2.08秒）。測試資料僅留本機忽略目錄；42份正式待確認保留。
