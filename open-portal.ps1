param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('citizen', 'professional')]
    [string]$Portal,
    [ValidateRange(1, 65535)]
    [int]$Port = 8000,
    [switch]$SkipBrowser
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$startScript = Join-Path $projectRoot 'start-local.ps1'
$baseUrl = "http://127.0.0.1:$Port"
$pageUrl = if ($Portal -eq 'citizen') { "$baseUrl/" } else { "$baseUrl/professional/" }

function Test-IntegratedService {
    try {
        $response = Invoke-WebRequest -Uri "$baseUrl/health" -UseBasicParsing -TimeoutSec 2
        return $response.StatusCode -eq 200
    }
    catch {
        return $false
    }
}

function Test-PortOccupied {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $client.Connect('127.0.0.1', $Port)
        return $true
    }
    catch {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

try {
    if (-not (Test-IntegratedService)) {
        if (Test-PortOccupied) {
            throw "Port $Port is occupied by another service. Find the existing PowerShell/Uvicorn window, press Ctrl+C, and retry."
        }
        if (-not (Test-Path -LiteralPath $startScript)) {
            throw "找不到啟動腳本：$startScript"
        }

        $arguments = "-NoProfile -ExecutionPolicy Bypass -NoExit -File `"$startScript`" -Port $Port"
        Start-Process -FilePath 'powershell.exe' -ArgumentList $arguments -WorkingDirectory $projectRoot -WindowStyle Normal | Out-Null

        $ready = $false
        for ($attempt = 0; $attempt -lt 120; $attempt++) {
            Start-Sleep -Milliseconds 500
            if (Test-IntegratedService) {
                $ready = $true
                break
            }
        }
        if (-not $ready) {
            throw "整合服務未能在 60 秒內啟動。請查看新開的服務 PowerShell 視窗。"
        }
        Write-Output "整合服務已就緒：$baseUrl"
    }
    else {
        Write-Output "Integrated service already running: $baseUrl"
    }

    if (-not $SkipBrowser) {
        Start-Process -FilePath $pageUrl
        Write-Output "已開啟：$pageUrl"
    }
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
