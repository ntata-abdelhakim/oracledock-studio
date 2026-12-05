#Requires -Version 5.1
<#
.SYNOPSIS
    Run the Playwright browser acceptance suite against the running console.

.DESCRIPTION
    The suite reads live state only. It never runs a lifecycle action, a backup
    or a restore. Output is captured to docs/evidence/e2e.txt so the result can
    be cited in the report and the presentation.

.EXAMPLE
    .\scripts\e2e.ps1
#>
[CmdletBinding()]
param(
    [string]$BaseUrl = 'http://127.0.0.1:8090',
    [string]$EvidencePath = ''
)

$ErrorActionPreference = 'Stop'
# Node writes UTF-8; Windows PowerShell otherwise decodes it as OEM and turns
# the Playwright separators into mojibake in the captured evidence.
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not $EvidencePath) {
    $EvidencePath = Join-Path $script:ProjectRoot 'docs\evidence\e2e.txt'
}

Write-Step "Checking console at $BaseUrl"
try {
    $null = Invoke-WebRequest -Uri "$BaseUrl/api/status" -UseBasicParsing -TimeoutSec 90
}
catch {
    Write-Fail "Console is not reachable at $BaseUrl. Start it with .\scripts\studio.ps1"
    exit $script:ExitPrereq
}

$frontend = Join-Path $script:ProjectRoot 'apps\studio\frontend'
$npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $npm) {
    Write-Fail 'npm was not found in PATH. Install Node.js 20 or newer.'
    exit $script:ExitPrereq
}

Write-Step 'Running Playwright browser acceptance suite (17 checks)'
$previousPreference = $ErrorActionPreference
Push-Location -LiteralPath $frontend
try {
    $ErrorActionPreference = 'Continue'
    $env:STUDIO_URL = $BaseUrl
    $output = (& npm run test:e2e 2>&1 | Out-String -Width 200)
    $rc = $LASTEXITCODE
}
finally {
    $ErrorActionPreference = $previousPreference
    Pop-Location
}

$header = @(
    'OracleDock Studio - browser acceptance evidence',
    ('Generated : {0}' -f (Get-Date).ToString('o')),
    ('Target    : {0}' -f $BaseUrl),
    ('Command   : npm run test:e2e (Playwright, installed Chrome)'),
    ('Exit code : {0}' -f $rc),
    ''
) -join [Environment]::NewLine
$directory = Split-Path -Parent $EvidencePath
if (-not (Test-Path -LiteralPath $directory)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}
Set-Content -LiteralPath $EvidencePath -Value ($header + $output) -Encoding UTF8

Write-Host $output
if ($rc -ne 0) {
    Write-Fail "Browser acceptance failed (exit $rc). Evidence: $EvidencePath"
    exit $script:ExitTest
}

Write-Ok "Browser acceptance passed. Evidence: $EvidencePath"
exit $script:ExitOk
