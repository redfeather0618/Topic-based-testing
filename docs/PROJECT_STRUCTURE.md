# 專題資料夾結構與清理紀錄

## 建議瀏覽方式

```text
專題專題/
├── index.html                  民眾版前端
├── main.py                     原有民眾版 FastAPI 路由
├── screening_api.py            五碼檢核 HTTP 路由
├── foi_screening/              規則引擎與資料模型（HTTP 端點開放五碼）
├── integrated_app.py            本機整合 FastAPI 入口
├── professional/
│   ├── index.html               專業版靜態頁面
│   ├── analysis_main.csv        程序不受理主表快照
│   ├── analysis_R01.csv … R09   九款程序細表快照
│   ├── llm_*.csv                案件、駁回、手術、論法衍生表
│   └── fin.pro.1-main/          舊版/原始專業版副本，暫保留
├── research_backend/
│   └── foi-research-api-main/   研究 API、爬蟲及其文件
├── outputs/
│   ├── foi-crawl-114-2025-02-07/ 本機研究 API 資料根
│   └── statistics-2026-11-28/   統計活頁簿
├── docs/
│   ├── forms/                   申請書 PDF/Word 範本
│   ├── superpowers/plans/       歷次工作計畫或稽核筆記
│   └── *.md                    操作、API、流程與結構說明
├── tests/                      已有的程式與整合檢查
├── api/                        API 用戶端輔助程式
├── 啟動*.cmd、open-portal.ps1   本機入口與選擇網站的啟動器
├── setup-local.ps1              建立/安裝本機 Python 環境
├── start-local.ps1              啟動 Uvicorn 整合服務
├── template.docx                民眾版下載申請書所用模板
├── .venv/                       本機 Python 虛擬環境（不應上傳）
└── .git/                        Git 版本資料（不可當作程式資料清除）
```

上圖是用途導覽，沒有移動啟動器、程式、資料或現有文件。啟動器以自身所在目錄定位其他檔案；`integrated_app.py`、`start-local.ps1` 也使用相對根目錄組合路徑。把這些檔案改放子目錄會要求同步改程式路徑及操作方式，因此目前將「說明分類」與「實際搬檔」分開處理。

## 分類原則

| 類別 | 路徑 | 是否可刪除／移動 | 原因 |
|---|---|---|---|
| 執行入口 | 根目錄 `*.cmd`、`*.ps1`、`integrated_app.py`、`main.py`、`screening_api.py` | 保留根目錄 | 啟動器與程式以目前根目錄路徑互相定位 |
| 民眾規則 | `foi_screening/` | 保留 | `/api/v1/screening` 從規則引擎呼叫五項規則 |
| 專業版頁面與資料 | `professional/index.html`、同層 14 份 CSV | 保持同層 | HTML 使用相對路徑 `./檔名.csv` 載入資料；`analysis_main.csv` 是不受理主表 |
| API 原始碼 | `research_backend/foi-research-api-main/` | 保留 | 安裝腳本與整合入口依此位置載入後端 |
| 本機 API 資料 | `outputs/foi-crawl-114-2025-02-07/` | 不清除 | 啟動腳本把 `FOI_DATA_ROOT` 指向此處，API 會讀取此資料根 |
| 報告檔 | `outputs/statistics-2026-11-28/` | 保留 | 整合服務明確掛載 `/statistics/`，README 也連結該活頁簿 |
| 專業版舊副本 | `professional/fin.pro.1-main/` | 目前保留，不作目前入口 | 現行整合服務掛載 `professional/` 根目錄；這個子目錄未被目前頁面引用，但移除可能破壞仍在使用的舊連結或比較依據 |
| 虛擬環境 | `.venv/` | 本機保留；不納入 Git | 啟動器要求 `.venv\Scripts\python.exe`；`setup-local.ps1` 可重建。`.gitignore` 已忽略它 |
| Git 歷史 | `.git/` | 保留 | 儲存本機版控資訊；刪除會失去此工作目錄的 Git 歷史/操作能力 |
| 申請書模板 | `template.docx` | 保留 | 民眾版使用 `fetch('./template.docx')` 產生申請書草稿 |
| 空目錄 | `site/` | 保留（目前未能移除） | 已確認為空且沒有程式引用；Windows 回報目錄正被其他程序占用，因此本次不強制刪除 |
| Python 快取 | `__pycache__/` | 已清理 | 只有自動產生的 `.pyc`；已被 `.gitignore` 忽略，可由 Python 再產生 |

## GitHub 上傳與本機運作的差異

- `.venv/` 和 `__pycache__/` 是本機環境/快取；不需要上傳。`.gitignore` 已排除它們。
- `outputs/foi-crawl-114-2025-02-07/` 是本機 API 使用的資料根，不等於 GitHub Pages 的網頁資料。勿因為檔案量大就直接刪除；若將來要把整個資料根推到 GitHub，應先檢查其中是否包含不適合公開的原始文件、資料庫或機密設定，並另外決定部署方式。
- 專業版靜態頁面需要 `professional/` 下的 HTML 和 14 份 CSV；民眾版模板需要根目錄的 `template.docx`。這些路徑以目前相對網址為依據，不宜任意分散。
- GitHub Pages 不執行 Python。它可以提供已提交的 HTML/CSV/Word 模板等靜態資源，但本機 FastAPI、爬蟲和本機資料庫不會因為上傳網頁檔而變成線上服務。

## 後續可選整理（本次未執行）

1. 若確認 `professional/fin.pro.1-main/` 永遠不再需要，先確認舊 URL 和設計比較用途，再移至明確命名的 `archive/`；目前不因「看起來舊」就刪除。
2. 若要減少 GitHub 下載體積，可另行檢查 `outputs/` 中哪些資料必須留在公開儲存庫。這會改變研究 API 的本機可用資料或已發佈報告，須逐檔確認後再處理。
3. 若未來改成真正線上 API 部署，再新增獨立部署設定和環境機密管理；不要把本機 `.venv/`、本機權杖或私有資料放進靜態網站。
