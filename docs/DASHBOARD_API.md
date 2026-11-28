# 專業版儀表板與研究 API

專業版以同源頁面 `/professional/` 提供。原本的資料庫與統計圖表從同一資料夾內的 `analysis_main.csv`、`llm_cases.csv`、`llm_rejections.csv`、`llm_surgeries.csv`、`llm_syllogisms.csv` 載入；這些資料不會被當成人工標註快照。

「最新 R 碼 API」頁籤直接呼叫同一 FastAPI 服務的唯讀端點：

- `GET /api/v1/rcode/results`：案號／R 碼／分類狀態篩選與分頁。
- `GET /api/v1/rcode/summary`：同快照統計。
- `GET /api/v1/rcode/exports/main.csv`：同快照 CSV 匯出。

三項 API 都使用 `Authorization: Bearer <權杖>`。列表取得 `snapshot_id` 後，統計與 CSV 會沿用相同快照及篩選條件。前端權杖欄不保存權杖；服務重啟後須貼上新權杖。

另可下載固定統計報告：`/statistics/五檔案統計分析_20261128.xlsx`。該活頁簿記錄五份來源檔的分析口徑、限制、解讀與圖表；它是資料快照，重新爬取或 API 有新結果時不會自動更新。

本機準備與啟動方式見 [INTEGRATION.md](INTEGRATION.md)。組長完整 API 契約與所有欄位仍以 `../research_backend/foi-research-api-main/docs/readonly-results-api.md`、`../research_backend/foi-research-api-main/docs/frontend-contract.md` 及執行中的 `/docs` 為準。
