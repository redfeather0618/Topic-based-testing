# 分類結果唯讀API接法

六個唯讀API已完成實作與驗收，使用main的此功能版本。2026-11-17已依使用者授權重啟維護者本機 `http://127.0.0.1:8000`，六個端點、篩選統計與CSV下載均通過實際HTTP驗收。其他部署更新程式後仍須重啟自己的API程序；localhost指各自電腦。

這些GET只讀取已保存的機器分類，不爬取、不重新分類、不改Sheet／人工資料／正式映射，也不覆寫原本的主表CSV。計數單位是PDF雜湊版本，不是正式Case。

## 端點與參數

| 方法／路徑 | 用途 |
|---|---|
| GET /api/v1/rcode/results | 分頁列表 |
| GET /api/v1/rcode/summary | 相同條件的統計 |
| GET /api/v1/rcode/filter-options | 相同條件下選項及數量 |
| GET /api/v1/rcode/review-queue | 固定needs_review的分頁清單 |
| GET /api/v1/rcode/exports/main.csv | 完整篩選集合的24欄CSV |
| GET /api/v1/rcode/exports/review.csv | 固定needs_review的24欄CSV |

全部帶 `Authorization: Bearer <自己的權杖>`。共同篩選參數：version、snapshot_id、document_id、case_number、case_year、date_from、date_to、dispute_category、status、r_code、uncertain_code、code_match、review_reason、sort_by、sort_order。

- r_code可重複，只篩既有明確YES，例如 `r_code=R03&r_code=R08`；code_match=any（預設）或all。
- uncertain_code可重複，只篩原始明列疑義碼，不當YES；兩個碼群組之間採AND，其餘欄位也採AND。
- case_number接受明確的114-5638或114年評字第005638號並正規化後精確比對，不按相似案號合併資料。
- case_year來自PDF首頁案號，不能用存放資料夾年度。date_from／date_to篩官方決定日期，含首尾；可跨年度、可單給一端。
- 缺來源或衝突日期不猜值、不符合日期篩選；各列附資料品質欄位，不改原分類status。
- sort_by=document_id（預設）或decision_date；sort_order=asc（預設）或desc；未知日期一律排最後，同值按document_id升冪。
- 只有results、review-queue接受page（預設1）和page_size（預設20，最多100）。統計／下載不接受頁碼，避免只匯出當頁。
- review-queue與review.csv固定needs_review，另傳status=classified回422。未知參數／非法碼／日期回422，不忽略錯字。

## 前端：同一快照查列表、統計與下載

第一次列表取得snapshot_id；翻頁、統計、選項與CSV請沿用該ID及同一組條件，避免爬蟲同時新增資料造成筆數差異。

```javascript
const headers = { Authorization: `Bearer ${token}` };
const filters = new URLSearchParams({ status: 'needs_review', r_code: 'R03' });
async function getJson(path, query) {
  const response = await fetch(`${baseUrl}/api/v1/rcode/${path}?${query}`, { headers });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message ?? `HTTP ${response.status}`);
  return body;
}
const listQuery = new URLSearchParams(filters);
listQuery.set('page_size', '20');
const page = await getJson('results', listQuery);
const pinned = new URLSearchParams(filters);
pinned.set('snapshot_id', page.snapshot_id);
const stats = await getJson('summary', pinned);
const options = await getJson('filter-options', pinned);
// 下一頁仍使用同一快照；不要把page_size傳給統計或下載。
const next = new URLSearchParams(pinned);
next.set('page', '2');
next.set('page_size', '20');
const nextPage = await getJson('results', next);

const csv = await fetch(`${baseUrl}/api/v1/rcode/exports/main.csv?${pinned}`, { headers });
if (!csv.ok) {
  const error = await csv.json();
  throw new Error(error.error?.message ?? `HTTP ${csv.status}`);
}
if (csv.headers.get('X-Snapshot-Id') !== page.snapshot_id) throw new Error('查詢快照不一致');
const blobUrl = URL.createObjectURL(await csv.blob());
const link = document.createElement('a');
link.href = blobUrl;
link.download = '主表.csv';
link.click();
// 使用完成後才URL.revokeObjectURL(blobUrl)。
```

一般主表下載比對results.total及summary.total_documents；待確認下載則比對review-queue或status=needs_review的一般列表。snapshot_id識別資料集合，不替你保存篩選條件，前端須一併傳相同filters。

快照目標保留15分鐘，重啟、過期或快取淘汰回409 snapshot_expired；前端重新取得列表與統計，不要只把CSV改用最新資料。snapshot與明給version不符回409。資料持續變動時建置會重試兩次，仍不穩定回503 snapshot_build_busy。

## 主要回應欄位

列表有snapshot_id、classification_version、快照建立／到期時間、count_unit=pdf_version、applied_filters、total、page、page_size、items、warnings及dataset_totals。

每列有doc-SHA識別碼、原始SHA、PDF案號陣列與單一分析案號、case_years、原始案號、分類狀態、r_codes、uncertain_codes、九碼YES／NO／UNCLEAR、review_reasons、原人工狀態、來源紀錄、來源品質、原檔索引狀態及既有明細／章節／PDF連結。不提供不存在的分類時間戳；快照時間不是分類時間。

- classified是機器分類狀態，不是人工檢核完成。needs_review原有資料原樣保留。
- uncertain_codes是原始明列的疑義碼；needs_review其他缺碼在r_code_decisions可能也是UNCLEAR，兩者不混算。
- 官方來源只按精確SHA關聯；沒有對照保留unmatched，多個日期／爭議類型衝突不任選一個。
- pdf_location_status=indexed只代表索引有位置，不能當作已驗證原檔bytes；實際下載仍由既有API驗SHA，可能回404／409。
- out_of_scope不列入不受理管理集合；dataset_totals另列排除數。

統計涵蓋狀態、單碼／多碼／無確認碼、逐碼YES及明列疑義數、案號年度、既有待確認理由及資料品質計數。多標籤逐碼合計可大於文件數。選項計數使用當前全部條件，不另忽略本欄條件。

CSV維持原24欄、UTF-8 BOM及既有機器草稿語意，沒有第25欄。CSV的document_id仍是年度案號；API doc-SHA保留在review_note。未完成Case欄位、姓名與簽核不補值。回應含X-Snapshot-Id、X-Classification-Version、X-Result-Count及attachment；原本自動生成CSV不被改寫。

## 空資料及錯誤

- 空根或無符合結果：列表／統計0，CSV只有表頭；新GET不建立分類或原檔索引DB。
- 不存在的歷史版本：404；目前版本在空根則正常空集合。
- 保存JSON／章節損毀或ID不符：503 result_index_unavailable，不靜默少算或修檔。
- metadata無法完整載入：不依賴來源的JSON查詢可附warnings降級；日期／爭議類型篩選、選項及CSV回503 source_metadata_unavailable，不假裝0筆。
- 真正沒有同SHA來源：保留null，仍可做代碼查詢及下載草稿；與來源讀取故障不同。
- 索引不可讀：保留原分類，以unavailable_index提示，不自動重建。

本次真實副本驗收：預設3171筆、待確認42筆、排除2筆；兩份完整下載CSV與既有檔逐bytes一致，九組篩選列表／統計／選項／CSV一致。詳見[本機驗收紀錄](readonly-results-acceptance.md)。
