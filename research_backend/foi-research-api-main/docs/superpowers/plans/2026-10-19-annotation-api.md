# 標註統計 API 實作計畫

目標：依已確認的docs/design/2026-10-15-annotation-api-roadmap.md第一階段，實作五碼統計及案件查詢。

架構：管理CLI檢查SHA-256與品質、建立不可變版本及原子current指標；API唯讀載入固定版本，沿用權杖／CORS。使用現有Python、FastAPI、Pydantic及portalocker，不新增依賴。

限制：僅R03/R04/R05/R07/R08；使用2026-10-16封存快照，不讀寫雲端、不提交真實資料、不執行模型。cohort預設annotated，reviewed要求主表雙完成；all仍須品質通過。未知標籤不是NO，零分母為null；R08細表檢核未知。資料版本為快照SHA-256。

覆核焦點：重複Case隔離、匯入失敗保留current、多版本不混用、圖表清單分母一致、暫緩碼及標註人姓名不外露。

- [x] 任務1：tests/api/test_annotations.py失敗測試；annotations_import.py與annotations_store.py，驗證主細表與原子版本匯入。
- [x] 任務2：統計與HTTP失敗測試；annotations_models.py、annotations_service.py、annotations_routes.py，接入app/config。
- [x] 任務3：管理CLI、JavaScript範例、真實封存資料唯讀驗收。
- [x] 任務4：中文文件、OpenAPI、全套測試、獨立覆核、提交及推送。

執行裁定：沿用先前已確認範圍直接實作；本機手動紀錄取代技能shell腳本。全版本品質排除數與本次查詢母數分開呈現，避免對無法辨識的壞資料列猜測篩選歸屬。圖表不提供不受理機率。

驗收：383 項測試通過；本機 HTTP 六端點核對封存資料 91／59／46 案。獨立覆核指出的日期／日數與 R08 狀態問題均以先失敗再通過的回歸測試修正。來源雜湊不變，原始資料及驗證產物不提交 Git。
