$randomBytes = New-Object byte[] 32
$randomGenerator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$randomGenerator.GetBytes($randomBytes)
$env:FOI_API_TOKEN = [Convert]::ToBase64String($randomBytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$randomGenerator.Dispose()
Write-Host "本次本機開發 API 權杖（貼到專業版查詢區；每次啟動都會更新）：$env:FOI_API_TOKEN" -ForegroundColor Yellow