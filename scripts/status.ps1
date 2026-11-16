#Requires -Version 5.1
<#
.SYNOPSIS
    Read-only status report for the OracleDock Studio deployment.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$null = Import-DotEnv
$state = Get-ProjectContainerState
if ($null -eq $state) {
    $health = 'missing'
}
elseif ($state.State.Health -and $state.State.Health.Status) {
    $health = $state.State.Health.Status
}
else {
    $health = $state.State.Status
}
$port = Get-ConfiguredPort
$bindHost = if ($env:ORACLE_BIND_HOST) { $env:ORACLE_BIND_HOST } else { '127.0.0.1' }

Write-Host 'OracleDock Studio status'
Write-Host '------------------------'

if ($null -eq $state) {
    Write-Host 'Container : not created'
}
else {
    Write-Host ("Container : {0} ({1})" -f $state.Name, $state.State.Status)
    Write-Host ("Health    : {0}" -f $health)
    Write-Host ("Started   : {0}" -f $state.State.StartedAt)
    Write-Host ("Image     : {0}" -f $state.Config.Image)
}

$mapping = @(Get-ContainersPublishingPort -Port $port | Where-Object { $_ -eq $script:ContainerName })
if ($mapping.Count -gt 0) {
    Write-Host ("Endpoint  : {0}:{1}/FREEPDB1 (published)" -f $bindHost, $port)
}
elseif ($null -ne $state -and $state.State.Status -eq 'running') {
    Write-Warn ("Port {0} is not published by {1}." -f $port, $script:ContainerName)
}
else {
    Write-Host ("Endpoint  : {0}:{1} (not published while stopped)" -f $bindHost, $port)
}

$volumeRaw = & docker volume inspect $script:VolumeName --format '{{.Mountpoint}}' 2>$null
if ($LASTEXITCODE -eq 0 -and $volumeRaw) {
    Write-Host ("Volume    : {0} ({1})" -f $script:VolumeName, ($volumeRaw | Select-Object -First 1))
}
else {
    Write-Host ("Volume    : {0} (not created)" -f $script:VolumeName)
}

$freeGB = Get-FreeDiskGB
if ($null -ne $freeGB) {
    Write-Host ("Disk free : {0:N2} GB" -f $freeGB)
    if ($freeGB -lt 10) { Write-Warn 'Free space is below the 10 GB operational guard.' }
}

$backups = Get-BackupSummary
if ($backups.Count -eq 0) {
    Write-Host 'Backups   : none'
}
else {
    $latest = $backups[0]
    Write-Host ("Backups   : {0} dump(s), newest {1} ({2:N1} MB)" -f $backups.Count, $latest.Name, ($latest.Length / 1MB))
}

Write-Host ''
Write-Host 'Legacy containers (read-only inspection, never modified):'
$legacyNames = @('oracle-db', 'funny_mccarthy')
$legacyRaw = & docker inspect $legacyNames 2>$null
$legacyObjects = @()
if ($legacyRaw) {
    $parsedLegacy = $legacyRaw | ConvertFrom-Json
    foreach ($item in $parsedLegacy) { $legacyObjects += $item }
}
foreach ($legacy in $legacyNames) {
    $obj = $legacyObjects | Where-Object { $_.Name -eq "/$legacy" } | Select-Object -First 1
    if (-not $obj) {
        Write-Host ("  {0,-15} not present" -f $legacy)
        continue
    }
    Write-Host ("  {0,-15} {1,-10} exit={2} oom={3}" -f $legacy, $obj.State.Status, $obj.State.ExitCode, $obj.State.OOMKilled)
}

exit $script:ExitOk
