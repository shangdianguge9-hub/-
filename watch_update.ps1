$ErrorActionPreference = "Stop"
$mutex = New-Object System.Threading.Mutex($false, "Local\RankScopeRankingUpdateWatcher")
if (-not $mutex.WaitOne(0)) { exit 0 }

$trigger = Join-Path $PSScriptRoot "trigger_update.ps1"
$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$lastSuccessDate = $null
$nextAttempt = Get-Date

while ($true) {
    try {
        $now = Get-Date
        $today = $now.Date.ToString("yyyy-MM-dd")
        if ($lastSuccessDate -ne $today -and $now -ge $nextAttempt) {
            & $powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File $trigger
            if ($LASTEXITCODE -eq 0) {
                $lastSuccessDate = $today
            } else {
                $nextAttempt = (Get-Date).AddMinutes(15)
            }
        }
    } catch {
        $nextAttempt = (Get-Date).AddMinutes(15)
    }
    Start-Sleep -Seconds 30
}
