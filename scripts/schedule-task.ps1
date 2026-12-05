#Requires -Version 5.1
<#
.SYNOPSIS
    Register or remove a Windows Scheduled Task that keeps the OracleDock
    Studio Console (and therefore the backup scheduler) running at logon.

.DESCRIPTION
    The in-process scheduler only fires while the console process is alive.
    This script registers a per-user Scheduled Task, "OracleDockStudio-Console",
    that launches scripts\studio.ps1 -NoBuild in a hidden window when the
    current user logs on, and restarts it if it exits unexpectedly.

    The task runs only while the user is logged on (Interactive logon type);
    it does not survive logoff, shutdown or sleep, and it never runs with
    elevated rights. No admin rights are required for a current-user task.

.PARAMETER Action
    Register (create or update the task), Unregister (remove it) or Status
    (show whether it exists and its state). Default: Status.

.PARAMETER Port
    Console port to pass through to studio.ps1 (default 8090).

.EXAMPLE
    .\scripts\schedule-task.ps1 -Action Register
    .\scripts\schedule-task.ps1 -Action Status
    .\scripts\schedule-task.ps1 -Action Unregister
#>
[CmdletBinding()]
param(
    [ValidateSet('Register', 'Unregister', 'Status')]
    [string]$Action = 'Status',
    [int]$Port = 8090
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

$TaskName = 'OracleDockStudio-Console'
$studio   = Join-Path $script:ProjectRoot 'scripts\studio.ps1'

function Get-ConsoleTask {
    return Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
}

switch ($Action) {
    'Status' {
        $task = Get-ConsoleTask
        if (-not $task) {
            Write-Step "Scheduled task '$TaskName' is not registered."
            Write-Step 'Backups run only while the console is open. Register with:'
            Write-Step "  .\scripts\schedule-task.ps1 -Action Register"
            exit $script:ExitOk
        }
        $info = $task | Get-ScheduledTaskInfo
        Write-Ok "Scheduled task '$TaskName' is registered."
        Write-Host "  State:        $($task.State)"
        Write-Host "  Last run:     $($info.LastRunTime)  (result $($info.LastTaskResult))"
        Write-Host "  Next run:     $($info.NextRunTime)"
        Write-Host "  Logon type:   current user, interactive session only"
        exit $script:ExitOk
    }

    'Unregister' {
        $task = Get-ConsoleTask
        if (-not $task) {
            Write-Step "Scheduled task '$TaskName' is not registered; nothing to do."
            exit $script:ExitOk
        }
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Ok "Removed scheduled task '$TaskName'. The console keeps running until stopped."
        exit $script:ExitOk
    }

    'Register' {
        if (-not (Test-Path -LiteralPath $studio)) {
            Write-Fail "studio.ps1 not found at $studio."
            exit $script:ExitPrereq
        }
        $python = Join-Path $script:ProjectRoot '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $python)) {
            Write-Fail "Python virtualenv not found; run .\scripts\studio.ps1 once first."
            exit $script:ExitPrereq
        }
        if (-not (Test-Path -LiteralPath $script:EnvFilePath)) {
            Write-Fail '.env is missing; the console would start without database credentials.'
            exit $script:ExitConfig
        }

        $existing = Get-ConsoleTask
        if ($existing) {
            Write-Step "Task '$TaskName' already exists; updating its definition."
        }

        $argumentList = @(
            '-NoProfile', '-WindowStyle', 'Hidden', '-ExecutionPolicy', 'Bypass',
            '-File', $studio, '-NoBuild', '-Port', "$Port"
        ) -join ' '

        $taskAction = New-ScheduledTaskAction `
            -Execute 'powershell.exe' `
            -Argument $argumentList `
            -WorkingDirectory $script:ProjectRoot

        $trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

        $settings = New-ScheduledTaskSettingsSet `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -StartWhenAvailable `
            -RestartCount 3 `
            -RestartInterval (New-TimeSpan -Minutes 1) `
            -ExecutionTimeLimit ([TimeSpan]::Zero) `
            -MultipleInstances IgnoreNew

        $principal = New-ScheduledTaskPrincipal `
            -UserId $env:USERNAME `
            -LogonType Interactive `
            -RunLevel Limited

        Register-ScheduledTask `
            -TaskName $TaskName `
            -Action $taskAction `
            -Trigger $trigger `
            -Settings $settings `
            -Principal $principal `
            -Description 'Starts the OracleDock Studio Console (and its backup scheduler) hidden at user logon.' `
            -Force | Out-Null

        Write-Ok "Registered '$TaskName': console + scheduler start hidden at your next logon (port $Port)."
        Write-Step 'It runs only while you are logged on and restarts up to 3 times if it exits.'
        Write-Step 'To start it now without re-logging:  Start-ScheduledTask -TaskName OracleDockStudio-Console'
        Write-Step 'To remove it:                        .\scripts\schedule-task.ps1 -Action Unregister'
        exit $script:ExitOk
    }
}
