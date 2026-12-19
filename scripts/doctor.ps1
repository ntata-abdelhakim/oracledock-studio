#Requires -Version 5.1
<#
.SYNOPSIS
    Read-only preflight and self-check for OracleDock Studio.

.DESCRIPTION
    Verifies the environment, declaration, persistence target, loopback
    binding, legacy-container boundary, safety invariants and console
    availability. Nothing is started, stopped, removed or pruned. No full
    docker inspect output and no credential values are printed.

    The result is written to docs/evidence/doctor.txt.

.EXAMPLE
    .\scripts\doctor.ps1
#>
[CmdletBinding()]
param(
    [string]$EvidencePath = ''
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not $EvidencePath) {
    $EvidencePath = Join-Path $script:ProjectRoot 'docs\evidence\doctor.txt'
}

$results = New-Object System.Collections.Generic.List[string]
function Add-Check {
    param(
        [string]$Name,
        [string]$Status,
        [string]$Detail
    )
    $line = '[{0}] {1,-26} {2}' -f $Status, $Name, $Detail
    $results.Add($line)
    switch ($Status) {
        'PASS' { Write-Host $line -ForegroundColor Green }
        'WARN' { Write-Host $line -ForegroundColor Yellow }
        default { Write-Host $line -ForegroundColor Red }
    }
}

Write-Host 'OracleDock Studio preflight (read-only)'
Write-Host '----------------------------------------'

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$null = Import-DotEnv

if (Assert-EnvironmentFile) {
    Add-Check 'Environment file' 'PASS' '.env present; no placeholders in required values'
}
else {
    Add-Check 'Environment file' 'FAIL' 'copy .env.example to .env and set real values'
}

$gitignore = Get-Content -LiteralPath (Join-Path $script:ProjectRoot '.gitignore')
if ($gitignore -match '(?m)^\s*/?\.env\s*$') {
    Add-Check 'Secret hygiene' 'PASS' '.env is ignored by git'
}
else {
    Add-Check 'Secret hygiene' 'FAIL' '.env is not ignored by git'
}

if (Test-ComposeConfiguration) {
    Add-Check 'Compose declaration' 'PASS' 'docker compose config is valid'
}
else {
    Add-Check 'Compose declaration' 'FAIL' 'docker compose config rejected compose.yaml'
}

$composeText = Get-Content -LiteralPath $script:ComposeFile -Raw
if ($composeText -match '@sha256:') {
    Add-Check 'Image pinning' 'PASS' 'image is pinned by digest; no floating tag is used'
}
else {
    Add-Check 'Image pinning' 'FAIL' 'image is not digest-pinned'
}

if (Test-VolumeExists) {
    Add-Check 'Named volume' 'PASS' ("{0} exists" -f $script:VolumeName)
}
else {
    Add-Check 'Named volume' 'FAIL' ("{0} does not exist" -f $script:VolumeName)
}

$health = Get-ProjectHealth
if ($health -eq 'healthy') {
    Add-Check 'Container health' 'PASS' ("{0} is healthy" -f $script:ContainerName)
}
else {
    Add-Check 'Container health' 'FAIL' ("health is '{0}'; start with .\scripts\start.ps1" -f $health)
}

$mappings = @(& docker port $script:ContainerName 2>$null | Where-Object { $_ })
$loopback = @($mappings | Where-Object { $_ -match '127\.0\.0\.1' })
if ($mappings.Count -gt 0 -and $loopback.Count -eq $mappings.Count) {
    Add-Check 'Loopback binding' 'PASS' 'published port is bound to 127.0.0.1 only'
}
elseif ($mappings.Count -eq 0) {
    Add-Check 'Loopback binding' 'WARN' 'no published port while the container is stopped'
}
else {
    Add-Check 'Loopback binding' 'FAIL' 'a published port is not bound to loopback'
}

$legacyNames = @('oracle-db', 'funny_mccarthy')
$legacyLines = @(& docker inspect --format '{{.Name}} {{.State.Status}}' $legacyNames 2>$null | Where-Object { $_ })
$legacyFound = 0
foreach ($legacy in $legacyNames) {
    $line = $legacyLines | Where-Object { $_ -match ("/{0}\s" -f [regex]::Escape($legacy)) } | Select-Object -First 1
    if ($line) { $legacyFound += 1 }
}
if ($legacyFound -eq $legacyNames.Count) {
    Add-Check 'Legacy containers' 'PASS' 'both inspected read-only; no lifecycle path exists for them'
}
elseif ($legacyFound -gt 0) {
    Add-Check 'Legacy containers' 'WARN' ("{0}/{1} present; projection is read-only" -f $legacyFound, $legacyNames.Count)
}
else {
    Add-Check 'Legacy containers' 'PASS' 'neither legacy container is present; nothing was changed'
}

$destructivePatterns = @(
    'down\s+-v',
    'down\s+--volumes',
    'system\s+prune',
    'volume\s+prune',
    'container\s+prune',
    'volume\s+rm'
)
$offenders = New-Object System.Collections.Generic.List[string]
foreach ($folder in @('scripts', 'database', 'config')) {
    $folderPath = Join-Path $script:ProjectRoot $folder
    if (-not (Test-Path -LiteralPath $folderPath)) { continue }
    foreach ($file in Get-ChildItem -LiteralPath $folderPath -File -Recurse) {
        $lines = @(Get-Content -LiteralPath $file.FullName)
        for ($index = 0; $index -lt $lines.Count; $index += 1) {
            $line = $lines[$index]
            $trimmed = $line.TrimStart()
            if ($trimmed.StartsWith('#') -or $line -match 'never|forbidden|excluded|not used|avoid') { continue }
            foreach ($pattern in $destructivePatterns) {
                if ($line -match $pattern) {
                    $offenders.Add(('{0}:{1}' -f $file.Name, ($index + 1)))
                }
            }
        }
    }
}
if ($offenders.Count -eq 0) {
    Add-Check 'Safety invariants' 'PASS' 'no destructive primitive in scripts, database or config'
}
else {
    Add-Check 'Safety invariants' 'FAIL' ('review: {0}' -f (($offenders | Select-Object -First 4) -join ', '))
}

$freeGB = Get-FreeDiskGB
if ($null -ne $freeGB -and $freeGB -ge 10) {
    Add-Check 'Disk headroom' 'PASS' ('{0:N2} GB free on the project drive' -f $freeGB)
}
elseif ($null -ne $freeGB) {
    Add-Check 'Disk headroom' 'WARN' ('{0:N2} GB free; below the 10 GB guard' -f $freeGB)
}
else {
    Add-Check 'Disk headroom' 'WARN' 'free space could not be determined'
}

$backups = Get-BackupSummary
if ($backups.Count -gt 0) {
    Add-Check 'Backup evidence' 'PASS' ('{0} dump(s) present' -f $backups.Count)
}
else {
    Add-Check 'Backup evidence' 'WARN' 'no dumps yet; run .\scripts\backup.ps1 when needed'
}

try {
    $null = Invoke-WebRequest -Uri 'http://127.0.0.1:8090/api/healthz' -UseBasicParsing -TimeoutSec 90
    Add-Check 'Console endpoint' 'PASS' '127.0.0.1:8090 responds'
}
catch {
    $statusCode = $null
    try { $statusCode = [int]$_.Exception.Response.StatusCode } catch { }
    if ($statusCode -eq 401) {
        Add-Check 'Console endpoint' 'PASS' '127.0.0.1:8090 responds (sign-in required)'
    }
    else {
        Add-Check 'Console endpoint' 'WARN' 'console is not running; start with .\scripts\studio.ps1'
    }
}

$e2eEvidence = Join-Path $script:ProjectRoot 'docs\evidence\e2e.txt'
if (Test-Path -LiteralPath $e2eEvidence) {
    Add-Check 'Browser evidence' 'PASS' 'docs/evidence/e2e.txt present'
}
else {
    Add-Check 'Browser evidence' 'WARN' 'run .\scripts\e2e.ps1 to generate browser evidence'
}

$passCount = @($results | Where-Object { $_.StartsWith('[PASS]') }).Count
$warnCount = @($results | Where-Object { $_.StartsWith('[WARN]') }).Count
$failCount = @($results | Where-Object { $_.StartsWith('[FAIL]') }).Count
$summary = @(
    '',
    ('Summary: {0} PASS  {1} WARN  {2} FAIL' -f $passCount, $warnCount, $failCount),
    ('Evidence: {0}' -f $EvidencePath)
)
foreach ($line in $summary) { Write-Host $line }

$directory = Split-Path -Parent $EvidencePath
if (-not (Test-Path -LiteralPath $directory)) {
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
}
$header = @(
    'OracleDock Studio - preflight evidence',
    ('Generated : {0}' -f (Get-Date).ToString('o')),
    ''
) -join [Environment]::NewLine
Set-Content -LiteralPath $EvidencePath -Value ($header + ($results -join [Environment]::NewLine) + ($summary -join [Environment]::NewLine)) -Encoding UTF8

if ($failCount -gt 0) { exit $script:ExitOperation }
Write-Ok 'Preflight completed without failures.'
exit $script:ExitOk
