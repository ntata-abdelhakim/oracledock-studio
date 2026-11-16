#Requires -Version 5.1
<#
.SYNOPSIS
    Stop the OracleDock Studio container without touching its data.

.DESCRIPTION
    Default action is `docker compose stop`, which honours the compose
    stop_grace_period (5 minutes) and lets Oracle shut down cleanly.
    -Remove runs `docker compose down` and KEEPS the named volume; there is
    deliberately no switch that deletes data.

.EXAMPLE
    .\scripts\stop.ps1
    .\scripts\stop.ps1 -Remove
#>
[CmdletBinding()]
param(
    [switch]$Remove,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$state = Get-ProjectContainerState
if ($null -eq $state) {
    Write-Step 'No project container exists; nothing to stop.'
    exit $script:ExitOk
}

if ($Remove -and -not $Force) {
    Write-Warn 'This removes the container and its network. The named volume oracledock_oracle_data is preserved.'
    $answer = Read-Host 'Continue? [y/N]'
    if ($answer -notmatch '^(y|yes)$') {
        Write-Step 'Aborted.'
        exit $script:ExitOk
    }
}

if ($Remove) {
    Write-Step 'Removing the container (volume kept)...'
    $rc = Invoke-Compose -ComposeArguments @('down', '--remove-orphans')
}
else {
    Write-Step 'Stopping the container gracefully...'
    $rc = Invoke-Compose -ComposeArguments @('stop')
}

if ($rc -ne 0) {
    Write-Fail "docker compose exited with code $rc."
    exit $script:ExitOperation
}

if (Test-VolumeExists) {
    Write-Ok "Done. Volume $script:VolumeName still exists."
}
else {
    Write-Warn 'Done, but the data volume was not found. It is created on first start.'
}
exit $script:ExitOk
