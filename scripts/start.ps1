#Requires -Version 5.1
<#
.SYNOPSIS
    Start the OracleDock Studio database and wait until it is healthy.

.DESCRIPTION
    Preflight checks (Docker engine, .env, compose configuration, disk space,
    port conflicts) are performed before `docker compose up -d`. The script
    then polls the container healthcheck for up to -TimeoutSeconds.

.PARAMETER TimeoutSeconds
    Maximum time to wait for the healthcheck to report healthy. Default 1200.

.PARAMETER MinimumFreeGB
    Refuse to start when the project drive has less free space. Default 10.

.PARAMETER SkipDiskCheck
    Bypass the free-space guard (not recommended).

.EXAMPLE
    .\scripts\start.ps1
#>
[CmdletBinding()]
param(
    [int]$TimeoutSeconds = 1200,
    [double]$MinimumFreeGB = 10,
    [switch]$SkipDiskCheck
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }
if (-not (Assert-EnvironmentFile)) { exit $script:ExitConfig }
if (-not (Test-ComposeConfiguration)) { exit $script:ExitConfig }

if (-not $SkipDiskCheck) {
    $freeGB = Get-FreeDiskGB
    if ($null -ne $freeGB -and $freeGB -lt $MinimumFreeGB) {
        Write-Fail ("Only {0:N2} GB free on the project drive. Oracle needs roughly 15-20 GB for image extraction, database files and redo/undo growth." -f $freeGB)
        Write-Fail ("Free space first, or re-run with -SkipDiskCheck at your own risk (minimum {0} GB)." -f $MinimumFreeGB)
        exit $script:ExitOperation
    }
}

$null = Import-DotEnv
$port = Get-ConfiguredPort
$conflict = @(Get-ContainersPublishingPort -Port $port | Where-Object { $_ -ne $script:ContainerName })
if ($conflict.Count -gt 0) {
    Write-Fail ("Port {0} is already published by: {1}" -f $port, ($conflict -join ', '))
    exit $script:ExitConflict
}

Write-Step "Starting OracleDock Studio (this can take several minutes on first boot)..."
$rc = Invoke-Compose -ComposeArguments @('up', '-d')
if ($rc -ne 0) {
    Write-Fail "docker compose up failed with exit code $rc."
    exit $script:ExitOperation
}

Write-Step "Waiting up to $TimeoutSeconds s for the container healthcheck..."
$healthy = Wait-ForProjectHealth -TimeoutSeconds $TimeoutSeconds
if (-not $healthy) {
    $state = Get-ProjectContainerState
    if ($state) {
        Write-Fail ("Container state: {0}; health: {1}" -f $state.State.Status, (Get-ProjectHealth))
    }
    else {
        Write-Fail 'Container does not exist after compose up. Check the output above.'
    }
    Write-Step 'Last 80 log lines:'
    $null = Invoke-Compose -ComposeArguments @('logs', '--tail', '80', $script:ComposeService)
    exit $script:ExitConflict
}

$bindHost = if ($env:ORACLE_BIND_HOST) { $env:ORACLE_BIND_HOST } else { '127.0.0.1' }
$service = if ($env:ORACLE_SERVICE) { $env:ORACLE_SERVICE } else { 'FREEPDB1' }

Write-Ok 'OracleDock Studio is healthy.'
Write-Host ''
Write-Host "  Container : $script:ContainerName"
Write-Host "  Endpoint  : ${bindHost}:${port}/${service}"
Write-Host "  Schema    : ORACLEDOCK_DEMO (password in .env)"
Write-Host "  Admin     : system (password in .env)"
Write-Host "  Volume    : $script:VolumeName"
Write-Host ''
Write-Host '  Next: .\scripts\test.ps1'
exit $script:ExitOk
