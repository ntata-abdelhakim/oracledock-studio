#Requires -Version 5.1
<#
.SYNOPSIS
    Run the Python test suite against the running database.

.DESCRIPTION
    Non-destructive tests run by default. Two opt-in flags cover the tests
    that change container state:
      -IncludePersistence    inserts a marker, recreates the container with
                             --force-recreate, and verifies the volume survived
      -IncludeBackupRestore  performs a Data Pump export and restores it into
                             the separate *_RESTORE schema

.PARAMETER TimeoutSeconds
    Passed to the test environment (default 1200).

.EXAMPLE
    .\scripts\test.ps1
    .\scripts\test.ps1 -IncludePersistence
#>
[CmdletBinding()]
param(
    [switch]$IncludePersistence,
    [switch]$IncludeBackupRestore,
    [int]$TimeoutSeconds = 1200
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$python = Join-Path $script:ProjectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Write-Fail 'Python virtual environment not found.'
    Write-Step 'Create it with: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt'
    exit $script:ExitConfig
}

if (-not (Assert-EnvironmentFile)) { exit $script:ExitConfig }
$null = Import-DotEnv

$health = Get-ProjectHealth
if ($health -ne 'healthy') {
    Write-Fail ("Database is not healthy (health: {0}). Start it with .\scripts\start.ps1" -f $health)
    exit $script:ExitConflict
}

$env:ORACLEDOCK_RUN_PERSISTENCE   = if ($IncludePersistence)   { '1' } else { '0' }
$env:ORACLEDOCK_RUN_BACKUP_TESTS  = if ($IncludeBackupRestore) { '1' } else { '0' }
$env:ORACLEDOCK_TEST_TIMEOUT      = "$TimeoutSeconds"
$env:PYTHONUNBUFFERED             = '1'

Write-Step 'Running: python -m unittest discover -s tests -v'
Push-Location -LiteralPath $script:ProjectRoot
try {
    & $python -m unittest discover -s tests -v
    $rc = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($rc -ne 0) {
    Write-Fail "Test suite failed with exit code $rc."
    exit $script:ExitTest
}

Write-Ok 'All executed tests passed.'
exit $script:ExitOk
