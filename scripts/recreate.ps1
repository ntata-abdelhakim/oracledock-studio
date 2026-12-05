#Requires -Version 5.1
<#
.SYNOPSIS
    Recreate the OracleDock Studio container while keeping its named volume.

.DESCRIPTION
    Runs `docker compose up -d --force-recreate` and waits for the healthcheck.
    The named volume oracledock_oracle_data is never removed.
#>
[CmdletBinding()]
param(
    [int]$TimeoutSeconds = 1200
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }
if (-not (Assert-EnvironmentFile)) { exit $script:ExitConfig }

Write-Step 'Recreating the container (named volume preserved)...'
$rc = Invoke-Compose -ComposeArguments @('up', '-d', '--force-recreate')
if ($rc -ne 0) {
    Write-Fail "docker compose up --force-recreate failed with exit code $rc."
    exit $script:ExitOperation
}

Write-Step "Waiting up to $TimeoutSeconds s for the container healthcheck..."
if (-not (Wait-ForProjectHealth -TimeoutSeconds $TimeoutSeconds)) {
    Write-Fail ("Container did not become healthy (health: {0})." -f (Get-ProjectHealth))
    exit $script:ExitConflict
}

Write-Ok ("Container recreated and healthy; volume {0} preserved." -f $script:VolumeName)
exit $script:ExitOk
