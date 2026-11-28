# 爬蟲操作

在repo根目錄執行。支援保險業／人壽保險，文件類型為評議決定書與不受理決定書。

```powershell
# 先看參數，不連網站
.\.venv\Scripts\python.exe ./foi_ods_crawler.py --help
# 兩類文件、只補下載新增／缺失／無效PDF
.\.venv\Scripts\python.exe ./foi_ods_crawler.py --roc-year 115 --document-types all --overlap-policy missing-only
# 只蒐集不受理決定書metadata
.\.venv\Scripts\python.exe ./foi_ods_crawler.py --roc-year 115 --document-types inadmissible --metadata-only --overlap-policy missing-only
```

`document-types`允許all、decision、inadmissible。日期範圍另用start-month/start-day/end-month/end-day。預設最小請求間隔0.5秒，暫時錯誤最多重試3次。

missing-only會重新查詢來源以發現新增文件，跳過已驗證的有效PDF；因此它不是直接沿用舊checkpoint跳過全部查詢。abort遇重疊中止；redownload會重抓，只有明確需要時才使用。非互動環境不要保留預設ask。

來源單次查詢有100筆限制，程式會依月、週、爭議類型及單日拆分。資料完整是相對於執行當下官方已公開範圍，不代表指定年度未公開部分也已取得。

輸出：data/foi_ods/metadata/保存metadata、checkpoint、validation與registry；data/foi_ods/pdfs/依年度、文件類型、爭議類型保存PDF。

完成需同時看validation.complete、scope_status、來源leaf筆數、重複筆數、metadata_errors與pdf_errors。metadata-only的完成不等於PDF已下載。來源原件不進Git，不自動上傳雲端。

`organize_foi_pdfs.py`會複製並核對雜湊，再更新記錄與處理舊檔；不是日常查詢前的必要步驟。使用前先閱讀其--help並備份metadata。

## 透過API操作資料擴充

已可使用HTTP建立背景補抓任務，詳見[維運指南](api-operations.md)及[前端串接教學](frontend-contract.md)。API固定missing-only、下載PDF、最小間隔0.5秒；不接受任意網址、輸出路徑或覆寫選項。CLI參數仍保留原能力。

API及本repo的CLI共用資料根目錄locks/crawl.lock，避免同時寫入。舊版其他repo的爬蟲沒有此鎖，不應同時對同一資料目錄執行；目錄整理工具也請在停機且沒有爬取任務時操作。舊metadata的data/foi_ods/pdfs相對路徑會依metadata所在的資料根目錄重定位；絕對路徑保持原值，其他自訂相對路徑仍依專案工作目錄解析。
