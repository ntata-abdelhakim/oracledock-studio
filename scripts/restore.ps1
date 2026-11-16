#Requires -Version 5.1
<#
.SYNOPSIS
    Restore a Data Pump dump, by default into a separate verification schema.

.DESCRIPTION
    Without -ReplaceLiveSchema the dump is remapped to ORACLEDOCK_DEMO_RESTORE
    and the live demonstration schema is untouched.
    -ReplaceLiveSchema is destructive: it asks for typed confirmation unless
    -Force is supplied.

.PARAMETER DumpFile
    File name or absolute path inside the container's /opt/oracle/backups.
    Defaults to the newest dump.

.PARAMETER ReplaceLiveSchema
    Import over ORACLEDOCK_DEMO, replacing existing objects.

.PARAMETER Force
    Skip the interactive confirmation (only with -ReplaceLiveSchema).

.EXAMPLE
    .\scripts\restore.ps1
    .\scripts\restore.ps1 -DumpFile oracledock_demo_20260101T120000Z.dmp
    .\scripts\restore.ps1 -ReplaceLiveSchema
#>
[CmdletBinding()]
param(
    [string]$DumpFile,
    [switch]$ReplaceLiveSchema,
    [switch]$Force
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$health = Get-ProjectHealth
if ($health -ne 'healthy') {
    Write-Fail ("Database is not healthy (health: {0}). Start it with .\scripts\start.ps1" -f $health)
    exit $script:ExitConflict
}

$null = Import-DotEnv

if ($ReplaceLiveSchema -and -not $Force) {
    Write-Warn 'You are about to overwrite the live ORACLEDOCK_DEMO schema with a dump.'
    $answer = Read-Host 'Type ORACLEDOCK_DEMO to confirm'
    if ($answer -ne 'ORACLEDOCK_DEMO') {
        Write-Step 'Aborted; nothing was changed.'
        exit $script:ExitOk
    }
}

$arguments = @(
    'exec', '-T', $script:ComposeService, 'bash', '/opt/oracle/scripts/db/restore.sh'
)
if ($DumpFile) { $arguments += $DumpFile }
if ($ReplaceLiveSchema) { $arguments += '--replace' }

Write-Step 'Running Data Pump import inside the container...'
$rc = Invoke-Compose -ComposeArguments $arguments

if ($rc -ne 0) {
    Write-Fail "Restore failed with exit code $rc (see output above)."
    exit $script:ExitOperation
}

Write-Ok 'Restore completed and verified.'
exit $script:ExitOk
