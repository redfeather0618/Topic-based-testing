# 組員自行啟動API、選時間區間爬取

主要使用方式：**clone程式 → 設定自己的資料根與權杖 → 啟動API → 選年度／日期／文件類型 → 自動下載存檔、索引、分類與CSV輸出 → API查詢**。不需要先取得PDF或資料庫，私人資料包僅供接續既有研究資料時選用。

使用Python 3.12與PowerShell 7；指令在repo根目錄執行。前端由組員負責，後端不自動寫入Google Sheet或人工資料。

**本文件日期範例已於2026-11-17實測：民國114年、2025-02-07至2025-02-07、兩類都抓。空資料根成功下載82份PDF，10份不受理自動分類並輸出CSV；詳見[真實爬取驗收](crawl-first-live-acceptance.md)。筆數是當次觀測，不是未來固定回傳數。**

## 1. 安裝程式

先取得私有repo存取權，安裝Git與Python 3.12：

```powershell
git clone https://github.com/CCCChrissss/foi-research-api.git
Set-Location foi-research-api
git checkout main
git pull --ff-only origin main
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-api-dev.txt
```

預設Python不是3.12時，可用已安裝的 `py -3.12 -m venv .venv`。不需Ollama、LLM金鑰、Google權杖或規則Excel；現行分類版本是 `rcode-full-reasons-10`。安裝依賴需能取得套件，不搬別人的虛擬環境。

## 2. 從空資料根啟動

先用自己的密碼管理器產生並保存不含空白的開發權杖，建議至少32字元。下面的資料根可自行選擇，必須可寫；程式和資料可以放不同磁碟。

```powershell
$env:FOI_DATA_ROOT = 'D:\FOI\crawler-data'
New-Item -ItemType Directory -Force -Path "$env:FOI_DATA_ROOT\pdfs","$env:FOI_DATA_ROOT\metadata" | Out-Null
$secret = Read-Host '輸入自己保存的API權杖，不含空白' -AsSecureString
$env:FOI_API_TOKEN = [System.Net.NetworkCredential]::new('', $secret).Password
$secret = $null
$env:FOI_ALLOWED_ORIGINS = 'http://localhost:5173,http://localhost:3000'
$env:FOI_ANNOTATION_ROOT = 'D:\FOI\annotations-local'
.\.venv\Scripts\python.exe -X utf8 -B -m foi_api --host 127.0.0.1 --port 8000
```

API佔用此視窗，Ctrl+C停止。程式不自動讀取.env，重開視窗需重設環境。每台電腦用自己的權杖，不交接維護者DPAPI。全新資料根的官方清單起初為空是正常情況，SQLite與索引會隨作業建立，不必先拿私人資料包或手動建立資料庫。

先確認來源使用條款及爬取授權，再呼叫爬蟲。**現行程式未讀取FOI_CRAWL_AUTHORIZED，設定0不會禁止爬取，不能當成權限閘門。** API有Bearer權杖保護；爬蟲亦會檢查robots，明確禁止時停止。這些檢查不代替來源授權。

## 3. 選時間區間建立任務

開啟 `http://127.0.0.1:8000/docs`，按Authorize輸入自己的同一權杖，不加Bearer前綴。選 `POST /api/v1/crawl-jobs`，例如：

```json
{
  "roc_year": 114,
  "document_types": "all",
  "start_date": "2025-02-07",
  "end_date": "2025-02-07"
}
```

| 欄位 | 用法 |
|---|---|
| roc_year | 民國年度，至少100，不可晚於台北時區當年 |
| start_date、end_date | 西元YYYY-MM-DD，同時提供且在指定民國年度內；起日不可晚於迄日 |
| document_types | all兩類都抓；decision只抓評議決定書；inadmissible只抓不受理決定書 |

省略兩個日期代表全年，第一次請明確選小區間，避免意外抓取全年。跨年度拆不同任務。範例區間可能沒有結果。API目前只支援既有人壽保險查詢範圍，不接受任意來源URL或其他業別。不要另傳auto_classify；符合條件的不受理文件會由現有流程自動分類。

也可另開PowerShell，用同一把權杖建立任務及查進度：

```powershell
$secret = Read-Host '輸入與目前API相同的權杖' -AsSecureString
$token = [System.Net.NetworkCredential]::new('', $secret).Password
$headers = @{ Authorization = "Bearer $token" }
$secret = $null
$token = $null
$base = 'http://127.0.0.1:8000'
Invoke-RestMethod "$base/healthz"
$body = @{ roc_year = 114; document_types = 'all'; start_date = '2025-02-07'; end_date = '2025-02-07' } | ConvertTo-Json
$createHeaders = $headers.Clone()
$createHeaders['Idempotency-Key'] = [guid]::NewGuid().ToString()
$job = Invoke-RestMethod "$base/api/v1/crawl-jobs" -Method Post -Headers $createHeaders -ContentType 'application/json' -Body $body
$job.job_id
# 保存回傳的status_url，之後反覆查詢即可，不要反覆POST建立新工作。
$statusUrl = $job.status_url
$job = Invoke-RestMethod "$base$statusUrl" -Headers $headers
$job | Select-Object job_id,status,progress,validation,classification,error
```

202只代表任務建立。以status_url輪詢queued／running，直到succeeded、partial、failed或interrupted。同一POST網路重送請重用原本的Idempotency-Key與參數；要新建另一個操作才換新鍵。同一資料根不要同時跑多個API或CLI爬蟲。

succeeded依來源完整性檢查判定，**不表示每份文件都分類成功或已人工檢核**；另看classification.failed、needs_review及items。partial表示來源未完整，failed看error，interrupted代表工作曾被中斷且不會自動重跑。

## 4. 自動存檔、索引、分類與CSV

1. 爬蟲下載官方PDF，保存來源URL、官方record_id及下載metadata。
2. PDF按查詢收錄年度、文件類型、爭議類別分目錄；兩類不混放，檔名可能帶來源record_id。
3. 兩類成功下載的文件都按原始bytes SHA-256建立可攜位置索引。
4. 只有來源類別為不受理且下載驗證通過的文件，才進入章節解析及完整判斷理由R Code分類。已保存的相同SHA與分類版本沿用快取。
5. 保存分類JSON、章節及來源版本紀錄，再更新該資料根、該分類版本的累計CSV，不需額外手動分類或匯出。

```text
<FOI_DATA_ROOT>/
  pdfs/roc114/評議決定書/<爭議類別>/<檔名>.pdf
  pdfs/roc114/不受理決定書/<爭議類別>/<檔名>.pdf
  metadata/                                   官方查詢及下載來源紀錄
  api/documents.sqlite3                       兩類原檔位置索引
  api/jobs.sqlite3                            背景工作與冪等紀錄
  api/sections/sections-v2/doc-<SHA>.json       章節快取
  api/rcode/rcode-full-reasons-10/doc-<SHA>.json
  api/rcode/rcode-full-reasons-10/csv/主表.csv
  api/rcode/rcode-full-reasons-10/csv/待確認.csv
```

資料夾roc年度不等於PDF案號年度，分析案號以PDF首頁為主；官方差異保留提示，不改原檔或檔名。下載失敗不會假造PDF；解析或驗證失敗看任務分類明細，不一定會出現在待確認CSV。

CSV與人工主表相同24欄，採UTF-8 BOM，但仍是文件層機器草稿，不是正式Case拆分或人工完成資料。多個已確認R Code都保留，原文矛盾與不足保留needs_review。主表CSV不含評議決定書；待確認CSV依已保存分類的needs_review篩選。CSV包含同資料根現有分類，不僅這次日期區間。若空資料根只抓評議決定書，CSV可能只有表頭；後端不會把評議決定書當成不受理。

不要在Excel佔用後端輸出CSV時更新資料；下載一份副本再分析。CSV不自動寫回Sheet；新增[唯讀結果與CSV下載API](readonly-results-api.md)，前端可按相同快照及篩選下載24欄CSV，不覆寫上述自動匯出檔。仍沒有.xlsx下載API。詳見[CSV欄位與限制](csv-export.md)。

## 5. 任務完成後查詢與下載

下列命令接續上面的PowerShell視窗，須先讓 `$job` 更新為已結束工作：

```powershell
$job = Invoke-RestMethod "$base$statusUrl" -Headers $headers
$job.classification
# 兩類文件皆可由document_index取得原檔ID。
$indexed = $job.classification.document_index | Where-Object { $_.status -eq 'indexed' } | Select-Object -First 1
if ($indexed) {
    $doc = $indexed.document_id
    Invoke-RestMethod "$base/api/v1/rcode/documents/$doc" -Headers $headers
    $download = Join-Path $env:TEMP "$doc.pdf"
    Invoke-WebRequest "$base/api/v1/rcode/documents/$doc/pdf?download=true" -Headers $headers -OutFile $download
    Get-FileHash $download -Algorithm SHA256
}
# 只有成功保存的不受理分類才有可查結果，評議決定書不會產生R Code結果。
$item = $job.classification.items | Where-Object { $_.document_id -and ($_.status -in @('classified','needs_review')) } | Select-Object -First 1
if ($item) { Invoke-RestMethod "$base$($item.result_url)" -Headers $headers }
```

下載SHA應與doc-後面的64位SHA一致。若本批無結果、仍在執行或全部下載失敗，就不會取得indexed項目，先查工作明細，不拿同名PDF替代。

| 功能 | API |
|---|---|
| 建立／查詢爬蟲工作 | POST /api/v1/crawl-jobs；GET /api/v1/crawl-jobs/{job_id} |
| 官方文件清單 | GET /api/v1/documents |
| 原檔資訊／下載 | GET /api/v1/rcode/documents/{document_id}；同路徑加 /pdf |
| 分類結果 | GET /api/v1/rcode/results/{document_id} |
| 原文章節 | GET /api/v1/rcode/sections/{document_id} |
| 官方來源分類版本 | GET /api/v1/rcode/records/{record_id}/versions |

所有業務API都需 `Authorization: Bearer <權杖>`。document_id是doc-加完整SHA，不是官方record_id或CSV的年度案號；分類items有result_url，兩類原檔在document_index。前端PDF請以帶權杖的fetch取得Blob後預覽／下載；詳細例子見[原檔API](portable-documents.md)與[前端契約](frontend-contract.md)。

每台電腦的localhost只指自己。共用一台後端時改用主機實際內網網址，並設定對應監聽與CORS，參閱[啟動與維運](api-operations.md)。不要將權杖放URL、程式碼或Git。

### 共用 PDF 的兩個 Case 與細表下載

2026-11-28 最終驗收以隔離 clone 從 GitHub 快轉到 `7249894`，沿用隔離資料和已封存草稿。主表命中 `113-3598-C1`、`113-3609-C1`，共用同一份 PDF，下載的 SHA-256 與文件 ID 一致。R01、R02 細表 CSV 均回傳 HTTP 200，各有兩列。每碼 4 段引文與草稿及 PDF 原文位置一致，隔離資料庫雜湊也一致。

先在組員的 repo 執行 `git pull --ff-only origin main`，再依第 2 節以原資料根重啟 API。以下範例使用前面已設定的 `$base` 和 `$headers`，且該資料根須已有相符 PDF 和已完成的細表草稿。只持有 repo 的組員可把案號換成本機已有的多案號文件。驗收用隔離資料未隨 Git 提供。

```powershell
$prefix = "$base/api/v1/rcode"
$first = Invoke-RestMethod "$prefix/results?case_number=113-3598" -Headers $headers
$second = Invoke-RestMethod "$prefix/results?case_number=113-3609" -Headers $headers
$expectedIds = @('113-3598-C1', '113-3609-C1')
# 同案號可能有不同 PDF 版本，逐一比對 document_id。
$shared = @($first.items | Where-Object {
    $_.document_id -in $second.items.document_id -and
    $_.r_codes -contains 'R01' -and $_.r_codes -contains 'R02' -and
    -not (Compare-Object $expectedIds @($_.case_aliases | ForEach-Object { $_.case_id }))
})
if ($shared.Count -gt 1) { $shared = @($shared | Where-Object pdf_sha256 -eq '2bec019369f191e9764838378f52cbc6a15e5663979c9c7a31aa53368711b953') }
if ($shared.Count -ne 1) { throw '請先選定一個兩案共用且已有細表的 PDF 版本' }
$item = $shared[0]
$doc = $item.document_id
$job = Invoke-RestMethod "$base/api/v1/details/documents/${doc}?version=$($item.classification_version)" -Headers $headers
if (-not $job.result) { throw '此 PDF 版本尚無可下載的細表結果' }

$outDir = Join-Path (Get-Location) 'handoff-downloads'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$pdfFile = Join-Path $outDir "$doc.pdf"
Invoke-WebRequest "$prefix/documents/$doc/pdf?download=true" -Headers $headers -OutFile $pdfFile
if ((Get-FileHash $pdfFile -Algorithm SHA256).Hash -ne $item.pdf_sha256) {
    throw '下載的 PDF 雜湊不符'
}
foreach ($code in @('R01', 'R02')) {
    $csvFile = Join-Path $outDir "$doc-$code.csv"
    Invoke-WebRequest "$base/api/v1/details/jobs/$($job.job_id)/exports/$code.csv" -Headers $headers -OutFile $csvFile
    $rows = @(Import-Csv -LiteralPath $csvFile -Encoding utf8)
    if (Compare-Object $expectedIds @($rows.案件編號)) { throw "$code 的 Case ID 不符" }
    $rows | Select-Object 案件編號, 關鍵依據原文
}
```

若查到多個共用版本，可以從 `$shared` 依已知 SHA-256 選定一筆，再從 `$item` 那行往下執行。兩個 Case 共用同一份草稿；這些 GET 查詢不新增標註工作。交付 XLSX 的 114-63 仍採 R05，收文日留空。

## 6. 保留既有42份待確認

維護者既有資料與私人快照中的42份needs_review繼續保留，不能改成人工完成、代簽、覆蓋人工資料或正式映射。**新資料根自行爬取不會自動帶入這42份，也不保證重現相同PDF bytes；新待確認數依自己的資料而定。**

建議自爬資料用 `D:\FOI\crawler-data`，選用的歷史快照用另一個資料根，避免把來源版本混成同一批結果。機器CSV、人工Sheet與正式映射維持分開；人工統計快照需另外授權匯入，未匯入相關端點可能回503，不影響爬蟲與PDF分類。

## 7. 常見問題

| 現象 | 處理 |
|---|---|
| 新啟動清單空白 | 尚未爬取屬正常；不需先拿資料包 |
| 401 | 核對目前API與前端使用同一權杖 |
| 422 | 檢查日期格式、民國年度、跨年度或多傳不支援欄位 |
| queued／running | 依status_url查進度，不重複建立新工作 |
| succeeded但needs_review或failed大於0 | 另看分類明細，工作完成不是分類全數通過 |
| PDF404／409 | 檢查原檔是否存在及SHA相符，勿用同名檔替代 |
| CSV空白 | 可能只有評議決定書、沒有資料或分類失敗；先看job明細 |
| CSV寫入失敗 | 關閉佔用的Excel、核對資料根可寫；已保存分類不必重判 |
| 瀏覽器CORS錯誤 | 核對前端完整來源及port，重設後重啟 |

## 8. 私人資料包（選用）

要接續維護者已整理的歷史PDF、分類及CSV，才向Chris取得私人ZIP與SHA-256校驗檔；自行爬取流程不以取得資料包為前提。資料包、PDF、SQLite、分類結果、人工資料與真實權杖均不放GitHub或Release。

選用資料包時，按下列附錄先核對檔案再重建索引，將FOI_DATA_ROOT改為解壓根目錄，之後沿用第2節自己的權杖與API啟動命令。資料包不能取代自己的權杖，不需重新爬取或分類。包內42份待確認保留原狀。

### 選用資料包：解壓與驗證


```powershell
Get-FileHash 'D:\Downloads\foi-data-20261117.zip' -Algorithm SHA256
# 與維護者提供的壓縮檔SHA-256一致，才繼續。
Expand-Archive -LiteralPath 'D:\Downloads\foi-data-20261117.zip' -DestinationPath 'D:\FOI'
$env:FOI_DATA_ROOT = 'D:\FOI\foi-data'
Test-Path "$env:FOI_DATA_ROOT\pdfs"
Test-Path "$env:FOI_DATA_ROOT\api\documents.sqlite3"
```

兩項都應為True。FOI_DATA_ROOT指向直接包含pdfs和api的資料夾，不是repo或pdfs本身。先驗證manifest，再重建；重建後SQLite bytes可能改變：

```powershell
.\.venv\Scripts\python.exe -c "import os,json,hashlib; from pathlib import Path; root=Path(os.environ['FOI_DATA_ROOT']).resolve(); files=json.loads((root/'handoff-manifest.json').read_text(encoding='utf8'))['files']; assert all((root/name).resolve().is_relative_to(root) and (root/name).is_file() and hashlib.sha256((root/name).read_bytes()).hexdigest()==expected for name,expected in files.items()),'資料缺少或雜湊不符'; print('資料包雜湊全部相符',len(files))"
if ($LASTEXITCODE -ne 0) { throw '資料包驗證失敗，請聯絡維護者，不要重跑分類掩蓋問題' }
.\.venv\Scripts\python.exe -X utf8 -B -m foi_storage.documents --data-root "$env:FOI_DATA_ROOT"
```

同一基準資料應回傳documents=6169、locations=6169、errors=[]。重建不修改PDF、不重新分類；也不補簽42份待確認。只有資料庫沒有PDF，不能下載原檔。


### 選用資料包：既有校驗資訊


- 檔名：`foi-data-20261117.zip`
- 大小：`917915577 bytes`（約918 MB）。
- SHA-256：`fbab0c3e9203de11e1e0be7e40ce058789b6d5bb9838de9281a3015d3ffff1a5`
- ZIP內有15,738個列入manifest的檔案，另加manifest本身。
- 驗收與限制見[私人資料包解壓驗收](team-handoff-acceptance.md)。資料包不會隨clone取得。

### 維護者附錄：重新製作私人資料包（選用）


先停止API、爬蟲及會寫入資料的工作，再建立新副本，來源不搬移、不改寫。需要包含：

```text
foi-data/
  pdfs/                                  受理、不受理及歷史原檔副本
  metadata/snapshot-<SHA-256>.json         官方來源唯讀快照
  api/documents.sqlite3                  可攜式文件位置索引
  api/rcode/rcode-full-reasons-10/         已完成分類JSON與CSV
  api/sections/                          章節快取
  handoff-manifest.json                   每個檔案的SHA-256
```

不要直接把整個舊data根目錄打包。不要帶 `.env`、`.venv`、權杖、DPAPI、`registry/sources.json`、舊搬移清單、工作歷史DB或人工標註資料。舊metadata內的歷史路徑保留原文，但官方清單及CSV標籤使用新metadata快照；原檔查詢使用新的相對路徑SQLite。

在維護者repo根目錄執行以下命令；交接目錄必須尚不存在，也不可位於來源內：

```powershell
$ErrorActionPreference = 'Stop'
$env:FOI_DATA_ROOT = 'C:\Projects\評議梳\data\foi_ods'
$env:FOI_HANDOFF_ROOT = 'C:\FOI-share\foi-data'
if (Test-Path $env:FOI_HANDOFF_ROOT) { throw '請另選全新交接目錄，不覆寫舊包' }
.\.venv\Scripts\python.exe -c "import os; from pathlib import Path; a=Path(os.environ['FOI_DATA_ROOT']).resolve(); b=Path(os.environ['FOI_HANDOFF_ROOT']).resolve(); assert a.is_dir() and not a.is_relative_to(b) and not b.is_relative_to(a),'來源與交接目錄不可重疊'"
if ($LASTEXITCODE -ne 0) { throw '資料路徑檢查失敗' }
New-Item -ItemType Directory -Path "$env:FOI_HANDOFF_ROOT\metadata","$env:FOI_HANDOFF_ROOT\api\rcode" | Out-Null
Copy-Item -LiteralPath "$env:FOI_DATA_ROOT\pdfs" -Destination "$env:FOI_HANDOFF_ROOT\pdfs" -Recurse
Copy-Item -LiteralPath "$env:FOI_DATA_ROOT\api\sections" -Destination "$env:FOI_HANDOFF_ROOT\api\sections" -Recurse
Copy-Item -LiteralPath "$env:FOI_DATA_ROOT\api\rcode\rcode-full-reasons-10" -Destination "$env:FOI_HANDOFF_ROOT\api\rcode\rcode-full-reasons-10" -Recurse
# SQLite使用備份介面；不要直接搬正在使用的DB或WAL。
.\.venv\Scripts\python.exe -c "import sqlite3,os; from pathlib import Path; src=sqlite3.connect((Path(os.environ['FOI_DATA_ROOT'])/'api/documents.sqlite3').as_uri()+'?mode=ro',uri=True); dst=sqlite3.connect(Path(os.environ['FOI_HANDOFF_ROOT'])/'api/documents.sqlite3'); src.backup(dst); dst.close(); src.close()"
if ($LASTEXITCODE -ne 0) { throw '資料包製作失敗，停止交接' }
# 彙集所有已登錄來源，保留metadata原bytes，按內容hash命名，避免同名覆寫。
.\.venv\Scripts\python.exe -c "import os,hashlib; from pathlib import Path; from foi_storage import source_files; target=Path(os.environ['FOI_HANDOFF_ROOT'])/'metadata'; [(target/('snapshot-'+hashlib.sha256(p.read_bytes()).hexdigest()+'.json')).write_bytes(p.read_bytes()) for p in source_files(Path(os.environ['FOI_DATA_ROOT']))]"
if ($LASTEXITCODE -ne 0) { throw '資料包製作失敗，停止交接' }
# 建立驗收清單；此步驟會讀取所有PDF雜湊，需要一些時間。
.\.venv\Scripts\python.exe -c "import os,hashlib,json; from pathlib import Path; root=Path(os.environ['FOI_HANDOFF_ROOT']); files={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}; (root/'handoff-manifest.json').write_text(json.dumps({'schema_version':1,'files':files},ensure_ascii=False,indent=2),encoding='utf8')"
if ($LASTEXITCODE -ne 0) { throw '資料包製作失敗，停止交接' }
```

每一步遇到錯誤應停止，不交付半成品。壓縮前確認必要資料夾及DB存在，再執行：

```powershell
Compress-Archive -LiteralPath $env:FOI_HANDOFF_ROOT -DestinationPath 'C:\FOI-share\foi-data-20261117.zip'
Get-FileHash 'C:\FOI-share\foi-data-20261117.zip' -Algorithm SHA256
```

壓縮檔及SHA-256透過已授權的私人Drive、內網共享或外接硬碟交接；提供實際位置及組員唯讀權限。**不放GitHub、Release或公開連結，不附維護者的權杖。**

2026-11-17基準：6,169個PDF版本，PDF合計983,744,551 bytes，另有分類與章節快取。3,173份分類JSON中，3,129 classified、42 needs_review、2 out_of_scope。46份metadata快照的官方清單有6,014筆記錄；這與PDF版本數是不同單位。
