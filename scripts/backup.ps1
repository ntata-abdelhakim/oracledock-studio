#Requires -Version 5.1
<#
.SYNOPSIS
    Create a Data Pump export of the demonstration schema in .\backups.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$health = Get-ProjectHealth
if ($health -ne 'healthy') {
    Write-Fail ("Database is not healthy (health: {0}). Start it with .\scripts\start.ps1" -f $health)
    exit $script:ExitConflict
}

if (-not (Test-Path -LiteralPath $script:BackupsDir)) {
    New-Item -ItemType Directory -Path $script:BackupsDir -Force | Out-Null
}

$before = @(Get-ChildItem -LiteralPath $script:BackupsDir -Filter '*.dmp' -File -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty Name)
$started = Get-Date

Write-Step 'Running Data Pump export inside the container...'
$rc = Invoke-Compose -ComposeArguments @(
    'exec', '-T', $script:ComposeService, 'bash', '/opt/oracle/scripts/db/backup.sh'
)

if ($rc -ne 0) {
    Write-Fail "Backup failed with exit code $rc (see output above)."
    exit $script:ExitOperation
}

$after = @(Get-ChildItem -LiteralPath $script:BackupsDir -Filter '*.dmp' -File -ErrorAction SilentlyContinue |
    Where-Object { $before -notcontains $_.Name -and $_.LastWriteTime -ge $started.AddMinutes(-1) } |
    Sort-Object LastWriteTime -Descending)

if ($after.Count -eq 0) {
    Write-Fail 'Backup command succeeded but no new .dmp file appeared in .\backups.'
    exit $script:ExitOperation
}

$dump = $after[0]
Write-Ok ("Backup created: {0} ({1:N1} MB)" -f $dump.FullName, ($dump.Length / 1MB))

$checksum = "$($dump.FullName).sha256"
if (Test-Path -LiteralPath $checksum) {
    Write-Host ("  Checksum: {0}" -f (Get-Content -LiteralPath $checksum -Raw).Trim())
}
exit $script:ExitOk
