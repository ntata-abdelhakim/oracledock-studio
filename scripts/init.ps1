#Requires -Version 5.1
<#
.SYNOPSIS
    Re-apply the idempotent schema bootstrap to a running database.

.DESCRIPTION
    The same script that runs on every container start is executed on demand
    with FORCE_INIT=1. Every step is guarded, so this is safe against an
    already-initialized database and can be used to recover from a partially
    applied initialization.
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

$null = Import-DotEnv

Write-Step 'Re-applying schema bootstrap (idempotent)...'
$rc = Invoke-Compose -ComposeArguments @(
    'exec', '-T', '-e', 'FORCE_INIT=1', $script:ComposeService,
    'bash', '/opt/oracle/scripts/startup/00_bootstrap.sh'
)

if ($rc -ne 0) {
    Write-Fail "Initialization failed with exit code $rc (see output above)."
    exit $script:ExitOperation
}

Write-Ok 'Schema bootstrap completed.'
exit $script:ExitOk
