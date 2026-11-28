# 中文術語與欄位說明

文件以繁體中文解釋；程式欄位、路徑與狀態值保留英文，送出請求時不可自行翻成中文。

| 術語 | 中文意思 |
|---|---|
| repository / repo | Git版本庫，保存程式與文件 |
| API / endpoint | 程式介面／端點，是HTTP路徑而非Python檔名 |
| base URL | 服務根網址，含協定、主機及必要連接埠 |
| origin / CORS | 前端來源／跨來源存取設定，與token驗證不同 |
| Bearer token | 放在Authorization標頭的存取權杖 |
| OpenAPI | 機器可讀的API規格，/docs預定提供互動文件 |
| metadata | 案號、日期、來源網址等描述資料，不是PDF全文 |
| checkpoint | 續跑檢查點，存在不代表已完成 |
| validation | 完整性檢查，必須看實際結果 |
| missing-only | 重新查詢來源，只補抓缺失或無效檔案 |
| idempotency key | 冪等鍵，同一次動作重送使用相同鍵，避免重複執行 |
| polling | 輪詢，定期查詢後端進度 |
| document / Case | 原始文件／人工拆分案件，一份文件可能含多個Case |
| cohort | 統計納入群組，例如標註完成或檢核完成 |
| dataset_version | 資料快照版本，不是程式版本 |
| SHA-256 | 檔案雜湊，用於核對內容完整性 |
| null | 未知、不適用或無法計算，不可直接當成0或False |
| deferred | 暫緩，本專案四個未完成規則不新增功能 |
| R code | 程序不受理原因代碼，可多碼並存 |

操作請見[中文串接教學](frontend-contract.md)。
