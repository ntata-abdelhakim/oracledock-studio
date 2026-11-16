#Requires -Version 5.1
<#
.SYNOPSIS
    Show OracleDock Studio container logs.

.EXAMPLE
    .\scripts\logs.ps1 -Tail 200
    .\scripts\logs.ps1 -Follow
#>
[CmdletBinding()]
param(
    [int]$Tail = 200,
    [switch]$Follow
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

if (-not (Test-DockerEngine)) { exit $script:ExitPrereq }

$arguments = @('logs', '--tail', "$Tail")
if ($Follow) { $arguments += '-f' }
$arguments += $script:ComposeService

Push-Location -LiteralPath $script:ProjectRoot
try {
    & docker compose @arguments
    $rc = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($rc -ne 0 -and -not $Follow) {
    Write-Fail "docker compose logs exited with code $rc."
    exit $script:ExitOperation
}
exit $script:ExitOk
