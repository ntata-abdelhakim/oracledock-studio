# OracleDock Studio - shared helpers for the PowerShell operator scripts.
# Dot-sourced by every script in this directory; never executed directly.
# Compatible with Windows PowerShell 5.1.

$script:ProjectRoot   = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$script:ComposeFile   = Join-Path $script:ProjectRoot 'compose.yaml'
$script:EnvFilePath   = Join-Path $script:ProjectRoot '.env'
$script:BackupsDir    = Join-Path $script:ProjectRoot 'backups'
$script:ComposeService = 'oracle-free'
$script:ContainerName  = 'oracledock-oracle'
$script:VolumeName     = 'oracledock_oracle_data'
$script:NetworkName    = 'oracledock_net'

$script:ExitOk         = 0
$script:ExitPrereq     = 1
$script:ExitConfig     = 2
$script:ExitConflict   = 3
$script:ExitTest       = 4
$script:ExitOperation  = 5

function Write-Step { param([string]$Message) Write-Host "[oracledock] $Message" }
function Write-Ok   { param([string]$Message) Write-Host "[oracledock] OK   $Message" -ForegroundColor Green }
function Write-Warn { param([string]$Message) Write-Host "[oracledock] WARN $Message" -ForegroundColor Yellow }
function Write-Fail { param([string]$Message) Write-Host "[oracledock] FAIL $Message" -ForegroundColor Red }

function Test-DockerEngine {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Write-Fail 'docker CLI not found in PATH. Install Docker Desktop and reopen the shell.'
        return $false
    }
    $null = & docker info 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Fail 'Docker Engine is not reachable. Start Docker Desktop and retry.'
        return $false
    }
    $null = & docker compose version 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Fail 'docker compose (v2) is not available.'
        return $false
    }
    return $true
}

function Invoke-Compose {
    param([Parameter(Mandatory = $true)][string[]]$ComposeArguments)
    Push-Location -LiteralPath $script:ProjectRoot
    try {
        # Out-Host keeps the command output visible without mixing it into the
        # pipeline; callers receive only the exit code.
        & docker compose @ComposeArguments | Out-Host
        $code = $LASTEXITCODE
    }
    finally {
        Pop-Location
    }
    return $code
}

function Invoke-Docker {
    param([Parameter(Mandatory = $true)][string[]]$DockerArguments)
    & docker @DockerArguments | Out-Host
    return $LASTEXITCODE
}

function Import-DotEnv {
    if (-not (Test-Path -LiteralPath $script:EnvFilePath)) { return $false }
    foreach ($line in (Get-Content -LiteralPath $script:EnvFilePath)) {
        $trimmed = $line.Trim()
        if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }
        $index = $trimmed.IndexOf('=')
        if ($index -lt 1) { continue }
        $name  = $trimmed.Substring(0, $index).Trim()
        $value = $trimmed.Substring($index + 1).Trim()
        if ($value.Length -ge 2 -and $value.StartsWith('"') -and $value.EndsWith('"')) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        if (-not (Test-Path -LiteralPath "Env:$name")) {
            Set-Item -Path "Env:$name" -Value $value
        }
    }
    return $true
}

function Assert-EnvironmentFile {
    if (-not (Test-Path -LiteralPath $script:EnvFilePath)) {
        Write-Fail 'Missing .env. Run: Copy-Item .env.example .env, then replace every __CHANGE_ME_*__ value.'
        return $false
    }
    $unresolved = @()
    foreach ($line in (Get-Content -LiteralPath $script:EnvFilePath)) {
        $trimmed = $line.Trim()
        if ($trimmed.Length -eq 0 -or $trimmed.StartsWith('#') -or -not $trimmed.Contains('=')) { continue }
        $name, $value = $trimmed.Split('=', 2)
        if ($name -in @('ORACLE_PWD', 'DEMO_SCHEMA_PASSWORD')) {
            if ([string]::IsNullOrWhiteSpace($value) -or $value -match 'CHANGE_ME') {
                $unresolved += $name
            }
        }
    }
    if ($unresolved.Count -gt 0) {
        Write-Fail ('.env still contains placeholder or empty values for: {0}' -f ($unresolved -join ', '))
        return $false
    }
    return $true
}

function Test-ComposeConfiguration {
    $rc = Invoke-Compose -ComposeArguments @('config', '--quiet')
    if ($rc -ne 0) {
        Write-Fail 'docker compose config rejected compose.yaml (see output above).'
        return $false
    }
    return $true
}

function Get-ProjectContainerState {
    Push-Location -LiteralPath $script:ProjectRoot
    try {
        $id = & docker compose ps -a -q $script:ComposeService 2>$null
    }
    finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0 -or -not $id) { return $null }
    $raw = & docker inspect $id 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $raw) { return $null }
    $parsed = $raw | ConvertFrom-Json
    if ($parsed -is [array]) { return $parsed[0] }
    return $parsed
}

function Get-ProjectHealth {
    $state = Get-ProjectContainerState
    if ($null -eq $state) { return 'missing' }
    if ($state.State.Health -and $state.State.Health.Status) { return $state.State.Health.Status }
    return $state.State.Status
}

function Test-ProjectHealthy {
    return ((Get-ProjectHealth) -eq 'healthy')
}

function Wait-ForProjectHealth {
    param([int]$TimeoutSeconds = 1200)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $last = ''
    while ((Get-Date) -lt $deadline) {
        $health = Get-ProjectHealth
        if ($health -ne $last) {
            Write-Step "health: $health"
            $last = $health
        }
        if ($health -eq 'healthy') { return $true }
        if ($health -eq 'missing' -or $health -eq 'exited' -or $health -eq 'dead') { return $false }
        Start-Sleep -Seconds 5
    }
    return $false
}

function Get-ConfiguredPort {
    if ($env:ORACLE_PORT) { return [int]$env:ORACLE_PORT }
    return 1521
}

function Get-ContainersPublishingPort {
    param([int]$Port)
    $names = & docker ps --filter "publish=$Port" --format '{{.Names}}' 2>$null
    if ($LASTEXITCODE -ne 0) { return @() }
    return @($names | Where-Object { $_ })
}

function Get-FreeDiskGB {
    $item = Get-Item -LiteralPath $script:ProjectRoot
    $driveName = $item.PSDrive.Name
    if (-not $driveName) { return $null }
    $drive = Get-PSDrive -Name $driveName -ErrorAction SilentlyContinue
    if (-not $drive -or $null -eq $drive.Free) { return $null }
    return [double]($drive.Free / 1GB)
}

function Test-VolumeExists {
    param([string]$Name = $script:VolumeName)
    $null = & docker volume inspect $Name 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Get-BackupSummary {
    if (-not (Test-Path -LiteralPath $script:BackupsDir)) { return @() }
    return @(Get-ChildItem -LiteralPath $script:BackupsDir -Filter '*.dmp' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending)
}
