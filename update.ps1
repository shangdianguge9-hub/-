param(
    [int]$Days = 1,
    [switch]$Public,
    [string]$Platform = "wechat"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($Public) {
    python scraper.py fetch --platform $Platform --period day --public --limit 10 --out data
} else {
    python scraper.py fetch --platform $Platform --period day --last $Days --state auth.json --limit 10 --out data
}

python build_site.py
python validate_data.py --input data/rankings.json --platform $Platform --period day --limit 10 --min-lists 2

Write-Host ""
Write-Host "更新完成：双击 index.html 即可查看最新页面。" -ForegroundColor Green
