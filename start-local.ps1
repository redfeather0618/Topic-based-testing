param(
    [ValidateRange(1, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonEnv = Join-Path $projectRoot '.venv\Scripts\python.exe'
$dataRoot = Join-Path $projectRoot 'outputs\foi-crawl-114-2025-02-07'

if (-not (Test-Path -LiteralPath $pythonEnv)) {
    throw '尚未建立本機環境。請先執行 setup-local.ps1。'
}
if (-not (Test-Path -LiteralPath (Join-Path $dataRoot 'metadata'))) {
    throw "找不到本機資料根目錄：$dataRoot"
}

$randomBytes = New-Object byte[] 32
$randomGenerator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$randomGenerator.GetBytes($randomBytes)
$env:FOI_API_TOKEN = [Convert]::ToBase64String($randomBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$randomGenerator.Dispose()
Write-Host "本次本機研究 API 權杖（供 API 用戶端使用；服務重啟後會更新）：$env:FOI_API_TOKEN" -ForegroundColor Yellow

$env:FOI_DATA_ROOT = $dataRoot
$env:FOI_ALLOWED_ORIGINS = "http://127.0.0.1:$Port,http://localhost:$Port"
Set-Location -LiteralPath $projectRoot
Write-Host "民眾版首頁：http://127.0.0.1:$Port/"
Write-Host "專業版入口：http://127.0.0.1:$Port/professional/"
Write-Host "API 文件：http://127.0.0.1:$Port/docs"
& $pythonEnv -m uvicorn integrated_app:app --host 127.0.0.1 --port $Port
