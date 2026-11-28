# 統一資料入口與目錄

`FOI_DATA_ROOT`是唯一正式寫入根；未設定時為repo父目錄的`data/foi_ods`。部署與組員電腦建議明確設定自己的絕對路徑，不複製維護者機器路徑。

```text
<FOI_DATA_ROOT>/
  pdfs/
    roc115/
      評議決定書/<爭議類別>/<來源檔名>.pdf
      不受理決定書/<爭議類別>/<來源檔名>.pdf
  metadata/                 來源查詢、下載及驗證中繼資料
  collections/              歷史metadata原bytes封存
  registry/sources.json     額外唯讀來源登錄（可選）
  api/jobs.sqlite3          任務及冪等鍵
  api/rcode/<VERSION>/      文件層分類結果
  api/rcode/events.sqlite3  官方record_id的分類事件歷史
  api/sections/<VERSION>/   PDF章節及逐字位置
  locks/                    API及爬蟲寫入鎖
```

類型目錄由來源標籤產生，不將兩類PDF混放。roc年度是來源查詢／收錄年度，不用來改寫PDF案號。跨年度案號、檔名後綴及同案不同bytes保留來源紀錄；分析案號以PDF首頁為主。

既有歷史目錄可由維護者以`scripts.catalog_sources`明確登錄為唯讀來源，不需要為前端複製PDF。新下載仍寫入同一正式根。詳細目錄整理、複製、搬移屬獨立維護工作，不應由前端任意指定來源路徑或刪檔。

```powershell
# 報告路徑須不存在；這個命令只做來源索引診斷。
.\.venv\Scripts\python.exe -X utf8 -B -m scripts.catalog_sources --report output/來源診斷.json
```

人工快照由`FOI_ANNOTATION_ROOT`另行管理，分類不回寫。`output/`、`deliverables/`、原始PDF、Sheet快照、工作簿及本機runtime不隨Git上傳。新clone不會取得維護者3,171份主表或42份待確認原檔；使用共用API或另行取得合法資料。
