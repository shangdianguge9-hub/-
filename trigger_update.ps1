param(
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$repo = "shangdianguge9-hub/-"
$logDir = Join-Path $env:LOCALAPPDATA "RankScope"
$logPath = Join-Path $logDir "update-trigger.log"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

function Write-Log([string]$Message) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz') $Message"
    Add-Content -LiteralPath $logPath -Value $line -Encoding UTF8
    Write-Host $line
}

try {
    $git = (Get-Command git.exe -ErrorAction Stop).Source
    $env:GCM_INTERACTIVE = "never"
    $credentialInput = "protocol=https`nhost=github.com`npath=$repo.git`n`n"
    $credentialText = $credentialInput | & $git credential fill
    if ($LASTEXITCODE -ne 0) {
        throw "Git Credential Manager 获取凭据失败"
    }

    $token = $null
    foreach ($line in ($credentialText -split "`r?`n")) {
        if ($line.StartsWith("password=")) {
            $token = $line.Substring("password=".Length).Trim()
        }
    }
    if (-not $token) {
        throw "Git 凭据中没有 GitHub token"
    }

    $headers = @{
        Authorization = "Bearer $token"
        Accept = "application/vnd.github+json"
        "X-GitHub-Api-Version" = "2022-11-28"
        "User-Agent" = "RankScope-Windows-Scheduler"
    }
    $body = @{
        ref = "main"
        inputs = @{
            force = [bool]$Force
        }
    } | ConvertTo-Json -Compress -Depth 4

    $uri = "https://api.github.com/repos/$repo/actions/workflows/pages.yml/dispatches"
    $response = Invoke-WebRequest -Method Post -Uri $uri -Headers $headers -ContentType "application/json" -Body $body -TimeoutSec 60 -UseBasicParsing
    if ($response.StatusCode -notin 200, 204) {
        throw "GitHub API 返回 HTTP $($response.StatusCode)"
    }
    Write-Log "云端更新工作流触发成功 (force=$([bool]$Force))"
    exit 0
}
catch {
    Write-Log "云端更新工作流触发失败: $($_.Exception.Message)"
    exit 1
}
