# 系統流程圖

```mermaid
flowchart TD
    User[使用者] --> Choice{選擇版本}
    Choice -->|雙擊民眾版啟動器| CitizenBrowser[瀏覽器 GET /]
    Choice -->|雙擊專業版啟動器| ProBrowser[瀏覽器 GET /professional/]
    Choice --> Launcher[open-portal.ps1 檢查服務]
    Launcher --> Server[start-local.ps1 啟動 Uvicorn]
    Server --> App[整合 FastAPI integrated_app.py]
    CitizenBrowser --> App
    ProBrowser --> App

    App --> CitizenPage[民眾版 index.html]
    CitizenPage --> ScreenPost[POST /api/v1/screening]
    ScreenPost --> FiveRules[五碼規則 R03 R04 R05 R07 R08]
    FiveRules --> CitizenResult[顯示程序檢核與資料不足提示]

    App --> ProPage[專業版靜態頁面]
    ProPage --> CsvLoad[載入 5 份 CSV]
    CsvLoad --> Dashboard[PapaParse 整理資料 Chart.js 繪製統計圖]
    ProPage --> WorkbookLink[GET /statistics/五檔案統計分析_20261128.xlsx]
    WorkbookLink --> Workbook[outputs/statistics-2026-11-28 統計活頁簿]

    ProPage --> RCodeApi[Bearer 權杖 GET /api/v1/rcode/results summary exports]
    RCodeApi --> ResearchApi[研究 API 唯讀查詢]
    ResearchApi --> CaseData[FOI_DATA_ROOT
outputs/foi-crawl-114-2025-02-07]
    RCodeApi --> RCodeView[顯示分類結果 統計與 CSV 下載]

    App --> LegacyApi[既有分析與申請書草稿 API]
    App --> ApiDocs[/docs API 文件/]
```

## 資料流說明

- 民眾版使用同源的 `/api/v1/screening`，目前顯示 R03、R04、R05、R07、R08 五碼；缺少的案件事實會標示資料不足或需人工確認。
- 專業版一般儀表板從 `professional/fin.pro.1-main/` 的五份 CSV 建立圖表；「下載統計活頁簿」取得 `outputs/statistics-2026-11-28/` 下的固定快照。
- 專業版「最新 R 碼 API」頁籤另向同一 FastAPI 服務查詢研究 API，需使用服務視窗當次產生的 Bearer 權杖。這個即時查詢與 CSV 統計快照分開呈現，不會混算。
- 本機啟動器先重用已運行的整合服務；若服務尚未啟動，會開啟 PowerShell 執行 Uvicorn，再打開所選頁面。
