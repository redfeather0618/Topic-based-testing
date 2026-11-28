# 與人工主表同欄位的CSV

CSV表頭已於2026-11-16唯讀核對`01_Case_Screening!A1:X1`，保留中英文欄名、換行與24欄順序。匯出不修改Google Sheet、人工快照或正式映射，不需要Google憑證。

## 自動與手動輸出

爬蟲完成一批分類後，自動更新該分類版本的累計CSV；不為每份PDF建立獨立資料夾。上傳分類API也會更新，快取命中時不重新判斷R Code。原始分類JSON及API回應繼續保留。

```text
<FOI_DATA_ROOT>/api/rcode/rcode-full-reasons-10/csv/主表.csv
<FOI_DATA_ROOT>/api/rcode/rcode-full-reasons-10/csv/待確認.csv
```

兩份CSV僅包含不受理文件；評議決定書的out_of_scope不納入。待確認檔依既有分類status=needs_review篩選，不改寫分類結果。

已有分類快取可直接轉出，不需重新讀PDF或重跑分類：

```powershell
.\.venv\Scripts\python.exe -m foi_rcode.csv_export --data-root C:\FOI-data
```

原有`python -m foi_rcode <PDF> --output <新目錄>`的CLI也使用同一24欄格式；JSON與CSV輸出至指定新目錄。CLI不會寫API快取。

## 欄位與語意

| 欄位 | 機器草稿填法 |
|---|---|
| document_id | 主表規格的年度-案件字號；PDF有多案號時留空，不任選第一個 |
| original_case_no | 抄錄PDF首頁原文，保留前導零及原始空白；沒有可靠原文時留空 |
| document_type | 已確認的不受理決定書；解析不足時UNCLEAR |
| dispute_category | 來源metadata精確SHA-256對照的標籤；不從資料夾名稱猜值，來源衝突留空並註記 |
| case_count、case_id、case_content、case_result | 尚未確認Case拆分，留空，不自行產生C1或請求摘要 |
| R01～R09 | 已確認碼YES；待確認碼UNCLEAR；分類完成時其餘碼NO；資料不足的其餘碼保留UNCLEAR |
| final_r_codes | 由YES欄計算，按R01～R09以`; `分隔，不包含UNCLEAR碼 |
| additional_legal_citations | 尚未實作其他法條抽取，留空，不表示文件沒有引用 |
| review_note | 文件層草稿限制、機器狀態、分類版本、PDF SHA-256、API文件ID及疑義 |
| 標註狀態、檢核狀態 | 未完成，表示尚未完成正式Case標註及人工檢核 |
| 標註者、檢核者 | 留空，不代填人工身分 |

這是文件層機器草稿，Case欄位尚未確認。不得直接以document_id覆蓋人工主表或冒稱已通過Case-level檢核。原有人工資料與機器CSV分開保存，既有人工簽核不會被改成未完成。

CSV的document_id依人工主表命名，例如115-82；API的document_id仍是doc-加完整SHA-256。API查詢請用原始JSON回應或review_note中的API文件ID，不能把115-82直接傳給文件雜湊查詢端點。

## Excel與API

使用UTF-8 BOM及標準CSV引號處理，可保留中文與表頭內的換行。分類明細仍回JSON，另有六個唯讀管理端點與CSV下載，見[結果管理接法](readonly-results-api.md)。CSV下載依同一快照與篩選產生，不覆寫本節既有自動匯出檔；沒有.xlsx匯出，也不會自動寫回Google Sheet。

CSV寫入失敗時，上傳API回503／CSV_EXPORT_FAILED；分類JSON仍保留，可排除檔案占用或權限問題後重試，不重跑已保存的分類。若Excel鎖住後端輸出檔，先關閉該檔再重試。CSV更新使用跨程序鎖與暫存檔替換，避免讀到單一檔案寫到一半的內容。

## 本機驗證

現行235項測試通過；既有3,171份文件層結果及42份待確認已轉出，並逐字核對目前Google主表24欄。真實HTTP上傳已保存PDF可自動更新CSV；9個版本查詢及42份待確認保持原狀，人工與分類JSON共3,202檔雜湊未變。這次只新增匯出，沒有重新判斷已完成的R Code。
