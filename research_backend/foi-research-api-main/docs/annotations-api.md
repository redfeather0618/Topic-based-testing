# 五碼標註統計 API：匯入、啟動與前端串接

本版已實作六個唯讀端點，僅涵蓋 R03、R04、R05、R07、R08。這是人工標註資料的查詢與統計，不會執行規則判定、模型推論或修改 Google Sheets。R01、R02、R06、R09 不提供統計或判定。

## 維護者：準備資料

沿用[API 維運指南](api-operations.md)的 Python 環境。取得授權的 schema_version=1 JSON 快照與同名 .sha256 檔；雜湊為 JSON 原始位元組的 SHA-256。真實快照不隨 Git 交付，新 clone 必須另外取得資料。

在 repo 根目錄執行：

```powershell
# 此目錄只存衍生資料；來源快照保持不變。
$env:FOI_ANNOTATION_ROOT = 'data/annotation_api'
.\.venv\Scripts\python.exe -m foi_api.annotations_import --snapshot ./data/annotations/snapshot.json
# 匯入命令不需要 API 權杖；啟動 HTTP 服務仍需要。
# FOI_API_TOKEN、FOI_DATA_ROOT、FOI_ALLOWED_ORIGINS 依維運指南設定。
.\.venv\Scripts\python.exe -m foi_api --host 127.0.0.1 --port 8000
```

FOI_ANNOTATION_ROOT 相對於 repo 根目錄，預設 data/annotation_api；也可用絕對路徑。CLI 的 --data-root 可覆蓋環境設定，啟動服務時須指向相同目錄。爬蟲的 FOI_DATA_ROOT 與標註目錄各自獨立。

快照可含全部工作表，但匯入器只解析 01_Case_Screening 與五碼細表，接受[新舊表名](annotation-data.md)。同碼新舊表同時存在、缺表、缺必要欄、雜湊不符會拒絕匯入。重複或不合法 Case、文件對照不一致、case_count 不符、非法標籤或 final_r_codes 矛盾的主表列會隔離，並記錄排除原因。來源檔案不會被修改。

資料存於 versions/<快照雜湊>/dataset.json，附衍生檔雜湊；current.json 指向目前版本。先完成驗證與寫入才原子切換指標，失敗保留原指標。重匯同一快照重用原版本及 imported_at；不同快照建立新版本，舊版本仍可查詢。匯入器不會覆寫既有版本，也沒有公開 HTTP 匯入端點。新版 Google Sheets 必須另行匯出並封存後才匯入，服務不會即時同步。

## 後續資料擴充：預檢、待發布與切換

建議更新時採下列三步。原 annotations_import 命令仍保留「匯入後立即啟用」以維持相容；需要先人工檢查時請用新的 annotations_updates 命令。

~~~powershell
# 1. 預檢，不寫入版本目錄、不更動目前版本。
# 報告父目錄需已存在，報告檔不可已存在；真實報告不要提交 Git。
.\.venv\Scripts\python.exe -m foi_api.annotations_updates check --snapshot ./data/annotations/snapshot.json --report ./output/annotation-quality.json
# 2. 保存待發布版本；API 仍讀目前版本。
.\.venv\Scripts\python.exe -m foi_api.annotations_updates stage --snapshot ./data/annotations/snapshot.json
# 3. 檢查報告後，把 stage 輸出的完整 dataset_version 填入再切換。
$version = '<完整64字元SHA-256>'
.\.venv\Scripts\python.exe -m foi_api.annotations_updates activate --version $version
~~~

三個子命令沿用 FOI_ANNOTATION_ROOT；若使用 --data-root，請放在子命令前，例如 annotations_updates --data-root ./data/annotation_api check --snapshot ...。

報告包含 checked_at、manifest 品質摘要、quarantine 主表來源列與排除原因、detail_issues 案件／碼別／來源列／問題代碼。預檢時間不是 imported_at；報告不含案件原文、標註者或檢核者欄位。缺表、非法格式或雜湊不符會使命令失敗；品質問題列可被隔離或標示，不會自動修正原始資料。沒有逐列定位的問題（例如孤立細表）仍以 manifest.quality_issue_counts 彙總呈現。

check 與 stage 各自重驗來源，請用 stage 回傳的版本識別碼核對報告，確認兩者相同後再 activate。stage 即使保存成功也不代表已發布；首次僅 stage 時，API 查目前版本仍回 503。activate 會重新檢查衍生檔雜湊，使用與匯入相同的鎖，最後才原子切換 current。

回復舊版時，以同一 activate 命令指定先前保存的 dataset_version；不會刪除新版或改寫舊版。切換失敗時目前指標保持不變。API 已指定版本的查詢不受目前版本切換影響。

這些是維護者在後端執行的管理命令，沒有新增 HTTP 寫入端點或前端頁面。是否發布含品質問題的資料由維護者檢查報告後決定，activate 不代表系統自動認定所有標註正確。

## 六個端點

全部加上 Authorization: Bearer <token>，沿用爬蟲 API 的權杖與 CORS。互動文件位於 /docs，型別契約見[OpenAPI](reference/openapi.json)。

| 方法與路徑 | 用途 |
|---|---|
| GET /api/v1/annotations/datasets/current | 目前版本、來源時間、品質摘要、群組筆數、可選篩選值 |
| GET /api/v1/annotations/stats/overview | 案件數、文件數、五碼任一 YES 案件數、狀態與結果分布 |
| GET /api/v1/annotations/stats/r-codes | 五碼各自 YES、NO、UNCLEAR、缺值、比例與細表品質 |
| GET /api/v1/annotations/stats/categories | 依爭議類別或文件類型分組 |
| GET /api/v1/annotations/cases | 分頁案件清單 |
| GET /api/v1/annotations/cases/{case_id} | 案件、五碼細項、原文依據與來源列號 |

current 不接受篩選。其餘端點共用以下查詢參數，未列出的參數拒絕為 422：

| 參數 | 說明 |
|---|---|
| dataset_version | 小寫 64 字元 SHA-256；省略則在該次請求解析目前版本 |
| cohort | annotated（預設）：主表標註完成；reviewed：主表標註與檢核均完成；all：全部品質通過案件 |
| case_number_year | 民國案號年度，例如 115；不是爬蟲決定年度 |
| document_type | 使用 current.available_filters 的中文完整值，例如不受理決定書；不是爬蟲的 inadmissible |
| dispute_category | 中文完整類別，精確比對 |
| r_code | 只收五碼，篩選該碼 YES 的案件 |
| group_by | 僅 categories 接受；dispute_category（預設）或 document_type |
| page / page_size | 僅 cases 清單接受；第 1 頁起，預設 20、最多 100 筆 |

清單依 case_id 字串升冪。明細也受 cohort 與其他篩選限制；查未完成案件必須用 cohort=all。官方爬蟲 record_id 與人工 case_id 不可直接互換；source_document_id 目前為 null，不猜測聯結。

## 前端：固定版本再畫圖與查案件

[可執行 JavaScript 範例](../examples/annotations-client.mjs)可供瀏覽器模組或 Node.js 使用。baseUrl 與 token 由執行時傳入；連線方式、CORS 與權杖取得見[前端串接教學](frontend-contract.md)。

```javascript
import { createAnnotationsClient } from "./examples/annotations-client.mjs";
const api = createAnnotationsClient(baseUrl, token);
const controller = new AbortController();
// dashboard 只傳共用篩選，不傳 page、page_size 或 group_by。
const dashboard = await api.dashboard({ cohort: "annotated" }, controller.signal);
console.log(dashboard.overview, dashboard.rCodes.items, dashboard.categories.items);
// 點擊圖表後沿用同一版本與篩選，確保列表與圖表母數一致。
const page = await api.cases({
  ...dashboard.filters, r_code: "R03", page: 1, page_size: 20,
}, controller.signal);
if (page.items.length) {
  const detail = await api.case(page.items[0].case_id, {
    ...dashboard.filters, r_code: "R03",
  }, controller.signal);
  console.log(detail.item.details.R03);
}
// 若要改分類方式，單獨呼叫 categories。
const byType = await api.categories({
  ...dashboard.filters, group_by: "document_type",
}, controller.signal);
// 離開畫面時 controller.abort() 可停止請求。
```

先取版本再帶入全部請求；使用者主動重新整理時才重新取得 current。請勿讓各圖表省略版本而在匯入期間混用新舊資料。

## 數字如何解讀

所有統計以 case_id 為單位，eligible_count 是套用本次篩選後的案件數；文件數另列 unique_document_count。excluded_count 是整份版本中被隔離的主表列數，excluded_count_scope 固定 dataset，不能把它當本次篩選的排除數。品質警告與主表隔離是不同概念，細表錯誤不刪除主表標籤。

- yes_share_all＝YES／全部符合條件案件；yes_share_known＝YES／（YES＋NO）。比例為 0 到 1，前端自行轉百分比；分母為零回 null。
- UNCLEAR 與空白分別計數，空白不是 NO；多碼可同時 YES，因此五碼比例加總可能超過 100%。
- positive_detail_count 只計結構檢查通過的 YES 細表；evidence_present_count 只確認有文字，不證明引文或語意正確。
- detail_reviewed_count 要求主表與有效細表的標註、檢核四個狀態皆已完成。R08 在本版一律保留細表狀態 unknown，即使來源另加狀態欄也不自動採用。
- 細表的 valid 只表示本版結構驗證通過，不等於事實完整、法律判斷正確或人工已檢核。日期空白按標註規則保留；已填日期須是有效西元 YYYY/MM/DD、YYYY-MM-DD 或明確民國年月日。R04／R05 已填日數須是非負整數，且與對應日期差一致。R05 只接受三種既有起算類型；不計算法定截止日、不改寫 YES。
- quality_issues 提供細表問題代碼；missing 表示缺細表，invalid 表示重複或格式／證據問題，not_positive 表示主表該碼不是 YES。
- API 不回傳標註者、檢核者欄位。案件原文仍屬授權研究資料。

coverage 固定 partial。現有樣本分布不能當一般使用者不受理機率，也不是預測模型準確率。

## 錯誤與驗收

沿用 {error:{code,message,details}} 格式。401 為權杖無效；422 包含不支援的 R code 或參數；404 包含版本不存在或篩選下找不到案件；503 表示尚未匯入、指標或衍生檔損壞，前端不能顯示為全零。正常零結果回空清單，比例 null。

2026-10-19 使用 2026-10-16 封存快照驗證：91 案、主表標註完成 59 案、主表雙狀態完成 46 案，主表排除 0 列；六端點本機 HTTP 與各群組的五碼、分類、列表筆數逐項核對。這些是該快照結果，不是即時 Google Sheets 狀態。完整驗證見[紀錄](validation.md)。尚未部署公網；組員實際連線需另外驗收。
