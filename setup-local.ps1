$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$apiRoot = Join-Path $projectRoot 'research_backend\foi-research-api-main'
$pythonEnv = Join-Path $projectRoot '.venv\Scripts\python.exe'
$requirements = Join-Path $apiRoot 'requirements-api.txt'
$pipTemp = Join-Path $projectRoot '.venv\pip-temp'

if (-not (Test-Path -LiteralPath $requirements)) {
    throw "找不到後端依賴清單：$requirements"
}

if (-not (Test-Path -LiteralPath $pythonEnv)) {
    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pythonCommand) {
        throw '請先安裝 Python 3.12，並將 python 加入 PATH。'
    }
    $versionLine = & python --version
    if ($versionLine -notmatch '^Python 3\.(12|13)\.') {
        throw "需要 Python 3.12 或 3.13，目前為 $versionLine。"
    }
    & python -m venv --without-pip (Join-Path $projectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw '建立專題虛擬環境失敗。' }
}

$sitePackages = Join-Path $projectRoot '.venv\Lib\site-packages'
New-Item -ItemType Directory -Force -Path $sitePackages | Out-Null
$env:TEMP = $pipTemp
$env:TMP = $pipTemp
New-Item -ItemType Directory -Force -Path $pipTemp | Out-Null
& python -m pip install --disable-pip-version-check --upgrade --target $sitePackages -r $requirements
if ($LASTEXITCODE -ne 0) { throw '安裝後端固定依賴失敗。' }
Write-Host '專題虛擬環境與最新後端依賴已準備完成。'
