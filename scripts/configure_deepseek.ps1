$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = if ($env:QF_RUNTIME) { [IO.Path]::GetFullPath($env:QF_RUNTIME) } else { Join-Path $root '.runtime' }
$secret = Read-Host 'Paste the DeepSeek API key and press Enter' -AsSecureString
try {
    if ($secret.Length -lt 8) { throw 'The key is empty or too short.' }
    $value = [Net.NetworkCredential]::new('', $secret).Password
    if ($value -notmatch '^[!-~]+$') { throw 'Paste the key only, without spaces or line breaks.' }
    New-Item -ItemType Directory -Path $runtime -Force | Out-Null
    $file = Join-Path $runtime 'deepseek.key'
    $secret | ConvertFrom-SecureString | Set-Content -LiteralPath $file -Encoding ascii -ErrorAction Stop
    Write-Host 'DeepSeek key saved for this Windows account.'
    Write-Host 'No service was started. Start the site with start_all.bat.'
    Write-Host 'If it is already running, run .\start_all.bat -RestartAgent from PowerShell in this folder.'
} finally {
    $value = $null
    $secret.Dispose()
}
