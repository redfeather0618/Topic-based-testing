# 驗證紀錄

## 2026-10-16 爬蟲API驗收

在獨立工作樹及Python 3.12.14虛擬環境執行，安裝requirements-api-dev.txt與可編輯screening套件。使用假來源與暫存目錄，不執行官方爬取或模型推論。

| 檢查 | 實際結果 |
|---|---|
| `python -m pytest tests screening/tests -o addopts= -q` | 356 passed：API 40、原爬蟲及整理22、規則回歸294 |
| 真實本機HTTP＋Node.js範例 | 成功、partial流程含建立／輪詢／查詢；另驗證failed回應 |
| 並發、重啟、作業系統鎖 | 同鍵重送、不同範圍衝突、跨程序互斥、殘留任務interrupted均通過 |
| 舊PDF相對路徑 | 換工作目錄仍辨識既有有效檔案，失敗測試後修正通過 |
| 非預期500與CORS | 合法來源可讀中文錯誤，不合法來源無Allow-Origin；失敗測試後修正通過 |
| `node --check examples/crawler-client.mjs` | 通過 |
| `uv pip check --python .venv/Scripts/python.exe` | 已安裝34個套件相容 |
| 既有metadata唯讀索引 | 3,489份去重文件：民國114年2,906份、115年583份；catalog_stale=false |
| 來源保全 | 讀取前後8個metadata JSON的SHA-256完全一致 |
| 獨立程式及最終文件覆核 | 無未解事項；指出的500 CORS問題已修正 |
| 說明文件及OpenAPI | 21份Markdown的相對連結無失效；OpenAPI快照與程式輸出相同 |
| `git diff --check` | 通過 |

唯讀索引驗證不等於逐份PDF重新驗證；本次沒有啟動服務寫入正式資料目錄。HTTP流程使用真的loopback連線與JavaScript fetch，但官方來源由測試runner替代。尚未驗證正式網站連線、組員網路、公網部署及真實下載端到端成功。標註統計及對話仍未實作。

本次API及爬蟲進度／鎖變更已超出初始匯入雜湊；以下保留歷史匯入紀錄，不宣稱目前所有檔案仍與原來源相同。

## 2026-10-15 匯入基線

日期：2026-10-15。在新repo目錄執行，使用原工作區現有Python及pytest環境，未執行正式網路爬取或模型推論。

| 檢查 | 實際結果 |
|---|---|
| 46個匯入程式與設定檔對照來源SHA-256 | 全部一致 |
| 根目錄unittest discover | 22項測試，全部通過 |
| screening/tests pytest | 全部通過；僅收集測試清單（collect-only）確認294項 |

測試透過PYTHONPATH指向screening/src；README提供新機器以可編輯安裝設定套件的方式。本次未聲稱在空白機器重新下載安裝全部依賴。

匯入清單見reference/import-manifest.json。初始46檔完全相同；提交檢查後僅移除organize_foi_pdfs.py與requirements.txt的多餘檔尾空行，清單另保存其來源雜湊及調整後雜湊。程式邏輯未改。Git可能正規化換行，匯入雜湊記錄的是匯入時工作檔位元組。

HTTP服務、部署、真實來源連線、相似檢索及對話功能均不在本次測試結果之內。

## 2026-10-19 標註統計 API

- 執行：python -m pytest tests screening/tests -o addopts= -q，383 項通過（原基線 359，加 24 項）。
- 六個標註端點驗證權杖、版本固定、五碼白名單、群組與分類、分頁、未知／空值及錯誤。
- 覆核發現 R04／R05 非法日期與日數可能列為有效細表，及 R08 額外狀態欄可能改變口徑；三項重現測試先失敗，修正後通過。另驗證空白合法日期、民國／西元日期、日期差不一致及起算類型限制。
- 原子指標寫入失敗保留舊版本；重匯同版本保留時間；衍生檔損壞回 503。沒有執行壓力或多人併發負載測試。
- 合成資料啟動本機 Uvicorn，透過 Node.js 執行 annotations-client.mjs，核對固定版本的圖表、列表與明細。
- 另對 2026-10-16T03:44:22.851Z 的 17 表封存快照匯入獨立衍生目錄，以本機 HTTP 驗證六個端點。獨立讀取主表核對 all=91、annotated=59、reviewed=46；五碼 YES／NO／UNCLEAR／缺值、圖表與清單、分類合計皆一致，主表排除 0。
- 來源 SHA-256：a85b5bca08e64db63833ecf13ac57b09c3b84b960139a24dadf6a17a221b27c6；前後雜湊一致。私人驗證報告保存在本機 output，不提交 Git。
- 未連 Google Sheets 或官方爬蟲來源、未呼叫模型、未部署公網。這次驗證不代表爬蟲官方連線已恢復，也不代表語意標註或法律結論經獨立確認。

## 2026-10-19 資料更新流程

- 全套命令 python -m pytest tests screening/tests -o addopts= -q：391 項通過，新增 8 項更新流程測試。
- 驗證預檢不建立版本目錄、報告排除原文與人名欄、拒絕覆寫既有檔案、首次待發布不建立 current、啟用及回復舊版、非法／不存在／損壞版本拒絕切換、指標寫入失敗保留目前版本。
- 以既有 2026-10-16 封存快照在獨立 output 目錄執行預檢、stage 及 activate。91／59／46 案，主表排除 0；來源雜湊與正式 data/annotation_api/current.json 前後一致。
- 本次沒有發布新的真實資料版本，沒有修改 Google Sheets，也沒有增加前端或 HTTP 寫入端點。正式更新需由維護者核對報告與 stage 的版本識別碼後執行 activate。
