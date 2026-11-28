# 中文說明文件入口

本頁以目前可執行功能為準；日期較早的設計、歷史驗收與`screening/`資料不代表目前PDF分類契約。來源PDF、人工工作簿、逐案結果與本機測試輸出不隨Git發布。

| 文件 | 用途 |
|---|---|
| [README](../README.md) | 現行範圍、快速啟動、限制與驗收摘要 |
| [前端API串接](frontend-contract.md) | 年度／日期篩選、兩類爬取、任務輪詢及不受理分類 |
| [API維運](api-operations.md) | 安裝、權杖、CORS、同網路連線及重啟 |
| [架構](architecture.md) | 模組分工、識別碼與資料流程 |
| [資料入口](workspace-data-entry.md) | 統一資料根、分層目錄及多來源唯讀索引 |
| [下載後自動分類](crawler-auto-classification.md) | 類型過濾、去重、重試及版本歷史 |
| [同主表24欄CSV](csv-export.md) | 自動匯出、欄位填法、Case與人工狀態邊界 |
| [PDF章節](pdf-sections.md) | 主文／判斷理由切分、原文座標及品質旗標 |
| [正常流程驗收](normal-flow-integration-20261116.md) | 226項測試、全量、9版本API及原文矛盾保留 |
| [OpenAPI快照](reference/openapi.json) | 可匯入工具；執行中服務的/openapi.json為準 |
| [爬蟲指南](crawler.md) | 命令列與官方來源使用限制 |
| [人工標註統計](annotations-api.md) | 另行匯入的唯讀快照與統計，非機器主表 |
| [人工資料格式](annotation-data.md) | 人工快照匯入及資料邊界 |
| [來源與權利](provenance.md) | 上游來源、接管及權利說明 |
| [接管說明](handover.md) | 現行交付及歷史五碼套件分界 |
| [開發規範](../CONTRIBUTING.md) | 開發及資料保護原則 |
| [變更紀錄](../CHANGELOG.md) | 發布與歷史紀錄 |

`docs/design/`是歷史設計與後續規劃，`screening/docs/`是既有事實規則套件說明；不作為本次九碼PDF分類的安裝入口。機器欄位、指令及專有名稱不為中文化而改名。
