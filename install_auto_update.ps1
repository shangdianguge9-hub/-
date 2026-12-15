$ErrorActionPreference = "Stop"
$watcher = Join-Path $PSScriptRoot "watch_update.ps1"
$powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
$command = '"' + $powershell + '" -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $watcher + '"'
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
New-Item -Path $runKey -Force | Out-Null
Set-ItemProperty -Path $runKey -Name "RankScopeRankingUpdate" -Value $command
Start-Process -FilePath $powershell -ArgumentList @("-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", $watcher) -WindowStyle Hidden
Write-Host "RankScope automatic update watcher installed."
Write-Host $command
