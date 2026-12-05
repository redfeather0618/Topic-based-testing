# 專題系統流程與技術說明

本文件依目前專題資料夾中的程式與檔案整理。它描述的是已能從程式碼確認的資料流；「可擴充」或文件中曾提到但目前網頁沒有呼叫的 API，會另外標明。

## 1. 本機啟動與整合服務

```mermaid
flowchart TD
    U[使用者] --> C{選擇版本}
    C -->|雙擊啟動民眾版.cmd| O[open-portal.ps1 citizen]
    C -->|雙擊啟動專業版.cmd| P[open-portal.ps1 professional]
    O --> H{127.0.0.1:8000/health 回應正常？}
    P --> H
    H -->|是| B[瀏覽器開啟指定網址]
    H -->|否| S[start-local.ps1]
    S --> ENV[設定 FOI_DATA_ROOT、API 權杖、CORS 來源]
    ENV --> V[Uvicorn 啟動 integrated_app:app]
    V --> I[integrated_app.py 組合 FastAPI]
    I --> R[研究 API create_app]
    I --> W[民眾版路由與五碼檢核路由]
    I --> M[掛載 /professional 與 /statistics 靜態目錄]
    R --> DB[outputs/foi-crawl-114-2025-02-07]
    B -->|/| CIT[民眾版 index.html]
    B -->|/professional/| PRO[professional/index.html]
    CIT --> W
    PRO --> M
```

`open-portal.ps1` 先呼叫 `/health`。若服務未啟動，它會另開 PowerShell 執行 `start-local.ps1`，等待服務就緒後才開瀏覽器。Uvicorn 綁定 `127.0.0.1`，所以這組啟動器是給本機使用。

## 2. 民眾版資料流

```mermaid
flowchart LR
    FORM[民眾版表單] --> LOCAL[瀏覽器 JavaScript 本地檢核]
    LOCAL --> RESULT[顯示資格結果、摘要與下一步]
    FORM -->|POST JSON /api/v1/screening| API[screening_api.py]
    API --> ENGINE[foi_screening 規則引擎]
    ENGINE --> FIVE[R03、R04、R05、R07、R08]
    FIVE --> VIEW[網頁顯示五碼結果及資料不足／人工確認提示]
    FORM -->|讀取 ./template.docx| DOC[填入申請資訊並產生 DOCX]
    DOC --> LIB[PizZip + docxtemplater]
    LIB --> FILE[瀏覽器下載申請書草稿]
```

- 前端會先在瀏覽器執行 `evaluateStatutoryRules(formData)`，再向同源 `/api/v1/screening` 傳送表單中可提供的資料。後端此端點目前明確只呼叫五項規則 R03、R04、R05、R07、R08；不能據此說 R01–R09 九款都已由此端點完整判斷。
- `screening_api.py` 用 Pydantic 模型接收日期、申訴/回覆狀態、先前評議及其他程序等欄位，再整理成 `ApplicationFacts`。欄位註解把未知值保留為 `None`；回應包含代碼、名稱、判定、理由、補充方式、法律依據、自陳及計算標記等資料，讓前端逐項呈現。
- 若檢核 API 連線失敗，頁面會顯示「目前無法連線五碼檢核 API」，不會把服務失聯偽裝成「資料不足」。GitHub Pages 不會執行這個本機 FastAPI，所以線上靜態頁的五碼 API 區塊無法連到本機服務；頁面本身的 JavaScript 表單檢核仍是另一條流程。
- 申請書由瀏覽器讀取根目錄的 `template.docx`，以 PizZip 與 docxtemplater 替換模板欄位並下載。這條目前不呼叫 `/api/v1/export-application`。
- `main.py` 還註冊 `/api/v1/analyze` 和 `/api/v1/export-application`；在目前 `index.html` 中沒有找到對這兩個路由的 `fetch` 呼叫，因此文件將它們列為已存在的後端路由，不列為目前頁面的必要呼叫流程。

## 3. 專業版資料流

```mermaid
flowchart TD
    B[瀏覽器開啟 professional/index.html] --> LOAD[PapaParse 讀取 professional/ 下 CSV]
    LOAD --> CSV[4 份 LLM 衍生表 + 1 份不受理主表 + R01 至 R09 九份細表]
    CSV --> JOIN[LLM 表以案號關聯；不受理細表以 PDF 首頁案號關聯]
    JOIN --> SEARCH[案號與條件搜尋、結果分頁、案件精析]
    JOIN --> SIM[關鍵字及字元片段比對後排序]
    JOIN --> ANALYTICS[依選定年度區間在瀏覽器重新聚合]
    ANALYTICS --> CHART[Chart.js 繪圖與統計卡片]
    USERFILE[使用者選擇 CSV 檔] --> PARSE[PapaParse 本機解析]
    PARSE --> JOIN
    B -->|本機整合服務| APISEPARATE[另可由 /docs 或 API 用戶端呼叫研究 API]
```

目前頁面明確列出並載入 14 份 CSV：`llm_cases.csv`、`llm_rejections.csv`、`llm_syllogisms.csv`、`llm_surgeries.csv`、`analysis_main.csv`、`analysis_R01.csv` 至 `analysis_R09.csv`。四份 `llm_*.csv` 以「案號」整理到實體案件；`analysis_main.csv` 是程序不受理主表；R01–R09 細表以「PDF首頁案號」關聯到不受理主表的 `document_id`。載入與統計都在瀏覽器內進行；「重新讀取資料庫」會重新讀同目錄的 CSV，手動選取 CSV 則只更新目前頁面記憶體中的解析資料，不會回寫磁碟。載入使用 `Promise.allSettled`，個別 CSV 失敗時頁面可能以部分資料運作，應查看已載入數量是否為 14/14。年度選擇依案號前綴篩選：113 選項用 `113`，114–115 選項用 `114` 或 `115`，不是按決定日期欄位切分。

### 專業版功能與實際計算口徑

| 頁面功能 | 程式中可確認的做法 | 使用目的與限制 |
|---|---|---|
| 案件搜尋與篩選 | 依案號、爭議類型、傷病、院所、爭點、手術、R 碼文字搜尋，並可按就醫型態、結果、標註維度篩選；表格分頁 | 讓使用者從已載入的快照找案件；篩選不會向 API 查詢新資料 |
| 相似案件 | 將輸入切成詞，檢查案件文字是否含詞；未命中時再檢查二字片段，依程式計算分數排序 | 是瀏覽器端字串啟發式排序，程式沒有呼叫 LLM、向量資料庫或語意搜尋 API；畫面文字「語意相似度」不代表採用語意模型 |
| 衍生特徵搜尋 | 以 R 碼、實體駁回依據關鍵字、手術方式三條件取交集 | 快速找具有指定欄位的案件；依 CSV 已有標籤篩選 |
| 不受理款次分佈 | 對 R01–R09 分別計數；一案可帶多個 R 碼，所以各款數字不是互斥分類 | 觀察各款標註頻率；不能把九款數值直接當成互斥圓餅比例 |
| 裁判結果 | 頁面目前分類為「不受理」、「不准許」、「部分准許」 | 顯示目前 CSV 的結果分類；程式沒有顯示「全部成立」這個獨立類別 |
| R01 補正 | 讀取 R01 細表的初始缺失、補正結果、最終剩餘缺失並分項計數 | 可看常見程序缺失及補正結果；只反映細表中有填寫的欄位 |
| R02、R06、R07、R08、R09 | 讀取各自細表中的情境、對象、既有程序或終結方式等欄位 | 依結構化細表作專項分析；標註品質與缺漏會影響統計 |
| 法律依據 Top 5 | 彙總 `llm_rejections.csv` 的「依據」，並對少數明列詞形做歸一 | 觀察常見引用依據；程式不是通用法條同義詞正規化器 |
| 手術熱度 | 彙總 `llm_surgeries.csv` 的手術名稱，列出最高頻項目；程式可見的名稱歸一規則有限 | 觀察被抽取的名稱頻率；不同寫法可能仍分開計數 |
| 爭議類型 Top 8 | 不受理案件讀 `analysis_main.csv` 的 `dispute_category`，沒有值時填「程序不受理爭議」 | 這是目前程式可見的分類口徑，不能直接解讀為官方標準爭議分類 |
| 時效數值 | R04 顯示申訴後送件間隔，R05 顯示可確認的逾期日數 | 這些不是「從送件到審結」的實際審理天數；目前程式沒有計算一般審理天數分佈 |
| 報表匯出 | `exportAuditReport()` 以目前整理後的案件列產生 UTF-8 CSV Blob | 匯出瀏覽器端資料；不是 Excel 活頁簿，也不會呼叫後端匯出端點 |

專業版 HTML 載入 Chart.js、PapaParse、Tailwind CSS、Lucide 等 CDN 資源。若瀏覽器無法連到 CDN，相關圖示、樣式或 CSV 解析功能可能無法完整載入。

## 4. 本機研究 API（與專業版 CSV 儀表板分開）

```mermaid
flowchart LR
    CLIENT[API 用戶端或 /docs] -->|Authorization: Bearer 權杖| APP[研究 FastAPI]
    APP --> AUTH[權杖驗證與唯讀路由]
    AUTH --> RESULTS[GET /api/v1/rcode/results]
    AUTH --> SUMMARY[GET /api/v1/rcode/summary]
    AUTH --> EXPORT[GET /api/v1/rcode/exports/main.csv]
    RESULTS --> DATA[FOI_DATA_ROOT 指定的本機資料根]
    SUMMARY --> DATA
    EXPORT --> DATA
```

`research_backend/foi-research-api-main/foi_api/app.py` 建立研究 FastAPI，並註冊 R 碼結果唯讀路由。`start-local.ps1` 將 `FOI_DATA_ROOT` 指向 `outputs/foi-crawl-114-2025-02-07`，每次啟動產生新的本機 Bearer 權杖。R 碼端點有權杖保護；這是本機研究 API。**目前 `professional/index.html` 沒有呼叫 `/api/v1/rcode/*`，因此 API 查詢結果不會自動進入 14 份 CSV 的儀表板，也不會改寫 CSV。**

## 5. 元件、技術與設計原因

| 元件／位置 | 已確認的技術 | 做什麼 | 為什麼採用／角色 |
|---|---|---|---|
| `index.html` | HTML、CSS、JavaScript | 顯示民眾表單，做前端表單檢核，向五碼 API 傳 JSON，從 Word 模板產生 DOCX | 瀏覽器負責互動與即時回饋；靜態頁也能放在 GitHub Pages，但 API 功能仍需服務端 |
| `main.py` | FastAPI、Pydantic | 提供首頁、既有 `/api/v1/analyze` 及 `/api/v1/export-application` 路由 | 保留現有民眾版服務邏輯；目前兩個 API 路由未被首頁 JavaScript 呼叫 |
| `screening_api.py` + `foi_screening/` | FastAPI、Pydantic、Python 規則引擎 | 驗證表單結構、把欄位轉成規則輸入，執行頁面開放的五項檢核 | 把資料接收/HTTP 回應與法律規則計算分開；未提供的資訊可維持未知，不必硬猜成「否」 |
| `integrated_app.py` | FastAPI、Starlette StaticFiles | 把研究 API、民眾版路由合併，提供專業版與統計目錄的靜態路徑 | 本機只需啟動一個 Uvicorn 程序，就能由同一服務存取兩個版本與其 API |
| `research_backend/foi-research-api-main/` | FastAPI、Bearer 認證、Pydantic；後端原專案 | 提供文件、R 碼分類結果、摘要、匯出以及其他研究端點 | 把受保護的資料服務和前端頁分離；它是本機 API 原始碼，不是 GitHub Pages 執行環境 |
| `professional/index.html` | HTML、JavaScript、PapaParse、Chart.js、Tailwind CSS、Lucide | 讀取 CSV、整理案件、搜尋/篩選/排序、計算儀表板、繪圖、匯出 CSV | 可在瀏覽器直接完成快照分析，靜態部署不需先架 Python；代價是資料更新要更新 CSV |
| `professional/*.csv` | CSV | 保存主表、R01–R09 細表與四份衍生資料快照 | 以一般文字表格作為頁面輸入，便於重新產生或替換；目前更新不會自動推送到 API |
| `template.docx` | Word OOXML 模板；PizZip、docxtemplater | 將表單內容填入申請書模板，再於瀏覽器下載 | 不必先呼叫後端產生文件；模板欄位由前端程式替換 |
| `start-local.ps1`、`open-portal.ps1`、`啟動*.cmd` | PowerShell、Uvicorn | 準備環境變數、檢查服務、啟動本機 ASGI 服務並開啟選定頁面 | 把手動終端機指令包成 Windows 雙擊入口；服務只綁 `127.0.0.1` |
| `outputs/` | 本機資料目錄、SQLite/檔案快照及 XLSX 報告 | 為 API 提供設定的資料根，並保存統計活頁簿 | 區分原始/服務資料與網站程式；目前兩類資料仍各自保存，不會互相自動重算 |
| GitHub Pages | 靜態網站託管 | 提供已發布的 HTML、CSV 及模板等檔案 | 適合不需伺服器的前端；不會執行 Python API、資料庫或爬蟲 |

本機服務使用 Uvicorn 作為 ASGI 執行器，FastAPI 定義 HTTP 路由和輸入模型。研究 API 使用 Bearer 權杖授權；頁面和服務同源提供時不需要為本機頁面另外繞過 CORS。這些分工讓網站檔案可獨立發布，但也代表靜態 Pages 與本機 API 必須視為兩種不同部署形態。

## 6. 本機與 GitHub Pages 的部署邊界

```mermaid
flowchart LR
    subgraph Local[本機 Windows]
      PY[Python + Uvicorn + FastAPI]
      L1[民眾版頁面]
      L2[專業版頁面與 14 CSV]
      L3[本機資料根與 API]
      PY --> L1
      PY --> L2
      PY --> L3
    end
    subgraph Pages[GitHub Pages 靜態網站]
      G1[民眾版 HTML、CSS、JavaScript、模板]
      G2[專業版 HTML 與已提交 CSV]
    end
```

- 本機啟動方式需要 Python 環境、`.venv`、研究 API 原始碼及 `outputs/foi-crawl-114-2025-02-07` 資料根。
- GitHub Pages 只提供提交到儲存庫的靜態檔案，不會執行 `integrated_app.py`、Uvicorn、爬蟲或 Bearer API。專業版 CSV 頁面可由靜態檔案運作；民眾版的伺服器五碼檢核與研究 API 不會因此部署上線。
- 統計活頁簿位於 `outputs/statistics-2026-11-28/五檔案統計分析_20261128.xlsx`。本機整合服務另掛載 `/statistics/`；目前專業版 HTML 沒有連到這個活頁簿的下載按鈕。GitHub Pages 是否能提供該檔，取決於它是否存在於已發布的儲存庫版本。

## 7. 主要原始碼索引

- [整合 FastAPI 入口](../integrated_app.py)：組合研究 API、民眾版路由，並掛載專業版與統計目錄。
- [民眾版前端](../index.html)、[原有民眾版路由](../main.py)、[五碼檢核路由](../screening_api.py)、[規則引擎](../foi_screening/)。
- [專業版頁面](../professional/index.html) 與 [專業版資料快照](../professional/)。
- [本機啟動器](../open-portal.ps1)、[本機服務腳本](../start-local.ps1)、[環境安裝腳本](../setup-local.ps1)。
- [研究 API 原始專案](../research_backend/foi-research-api-main/) 與 [本機資料根](../outputs/foi-crawl-114-2025-02-07/)。
