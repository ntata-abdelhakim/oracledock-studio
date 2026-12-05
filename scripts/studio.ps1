#Requires -Version 5.1
<#
.SYNOPSIS
    Launch the OracleDock Studio Console (local web UI).

.DESCRIPTION
    Checks the Python virtualenv, installs backend dependencies if needed,
    builds the React frontend when it is missing or stale, and starts the
    FastAPI server on http://127.0.0.1:8090.

    The console is a host-side application: it talks to the Oracle container
    through python-oracledb and invokes the audited PowerShell wrappers for
    lifecycle, backup and test operations. It never exposes the Docker socket
    to the browser.

.PARAMETER Port
    TCP port for the local console (default 8090).

.PARAMETER NoBuild
    Skip the frontend build even if sources are newer than dist/.

.PARAMETER Open
    Open the console in the default browser after a short delay.

.EXAMPLE
    .\scripts\studio.ps1 -Open
#>
[CmdletBinding()]
param(
    [int]$Port = 8090,
    [switch]$NoBuild,
    [switch]$Open
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_common.ps1')

$root      = $script:ProjectRoot
$venv      = Join-Path $root '.venv'
$python    = Join-Path $venv 'Scripts\python.exe'
$backend   = Join-Path $root 'apps\studio\backend'
$frontend  = Join-Path $root 'apps\studio\frontend'
$distIndex = Join-Path $frontend 'dist\index.html'
$requirements = Join-Path $backend 'requirements.txt'

if (-not (Test-Path -LiteralPath $python)) {
    Write-Fail "Python virtualenv not found at $venv."
    Write-Step 'Create it with: python -m venv .venv'
    exit $script:ExitPrereq
}

Write-Step 'Checking backend dependencies...'
$null = & $python -c "import fastapi, uvicorn, oracledb, sqlglot" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Step 'Installing backend requirements into .venv...'
    & $python -m pip install --quiet --disable-pip-version-check -r $requirements
    if ($LASTEXITCODE -ne 0) {
        Write-Fail 'pip install failed. See the output above.'
        exit $script:ExitPrereq
    }
}

function Test-FrontendBuildStale {
    if (-not (Test-Path -LiteralPath $distIndex)) { return $true }
    $built = (Get-Item -LiteralPath $distIndex).LastWriteTimeUtc
    $sources = @(
        (Join-Path $frontend 'src'),
        (Join-Path $frontend 'index.html'),
        (Join-Path $frontend 'package.json'),
        (Join-Path $frontend 'vite.config.ts')
    )
    foreach ($source in $sources) {
        if (-not (Test-Path -LiteralPath $source)) { continue }
        $item = Get-Item -LiteralPath $source
        if ($item.PSIsContainer) {
            $newest = Get-ChildItem -LiteralPath $source -Recurse -File |
                Sort-Object LastWriteTimeUtc -Descending |
                Select-Object -First 1
            if ($newest -and $newest.LastWriteTimeUtc -gt $built) { return $true }
        }
        elseif ($item.LastWriteTimeUtc -gt $built) { return $true }
    }
    return $false
}

if (-not $NoBuild) {
    if (Test-FrontendBuildStale) {
        $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
        if (-not $npm) {
            Write-Fail 'npm was not found in PATH. Install Node.js 20+ or pass -NoBuild with an existing dist/.'
            exit $script:ExitPrereq
        }
        if (-not (Test-Path -LiteralPath (Join-Path $frontend 'node_modules'))) {
            Write-Step 'Installing frontend dependencies (first run)...'
            Push-Location -LiteralPath $frontend
            try { & $npm.Source install } finally { Pop-Location }
            if ($LASTEXITCODE -ne 0) {
                Write-Fail 'npm install failed.'
                exit $script:ExitPrereq
            }
        }
        Write-Step 'Building the frontend...'
        Push-Location -LiteralPath $frontend
        try { & $npm.Source run build } finally { Pop-Location }
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $distIndex)) {
            Write-Fail 'Frontend build failed. See the output above.'
            exit $script:ExitPrereq
        }
        Write-Ok 'Frontend build ready.'
    }
}

if (-not (Test-Path -LiteralPath $distIndex)) {
    Write-Fail 'Frontend build missing. Run without -NoBuild or build manually: cd apps/studio/frontend; npm run build'
    exit $script:ExitConfig
}

if (-not (Test-Path -LiteralPath $script:EnvFilePath)) {
    Write-Warn '.env is missing; database features will be limited until it exists.'
}

function Test-PortAvailable {
    param([int]$Port)
    $listener = $null
    try {
        $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        return $true
    }
    catch {
        return $false
    }
    finally {
        if ($null -ne $listener) { $listener.Stop() }
    }
}

$listener = Test-PortAvailable -Port $Port
if (-not $listener) {
    Write-Fail "Port $Port is already in use. Stop the other process or choose another port."
    exit $script:ExitConflict
}

$url = "http://127.0.0.1:$Port"
Write-Step "Starting OracleDock Studio Console on $url"
Write-Step 'Press Ctrl+C to stop the console. The Oracle container is not affected.'

if ($Open) {
    Start-Process -FilePath 'powershell.exe' -ArgumentList @(
        '-NoProfile', '-WindowStyle', 'Hidden', '-Command',
        "Start-Sleep -Seconds 2; Start-Process '$url'"
    ) | Out-Null
}

Push-Location -LiteralPath $backend
try {
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
    $exitCode = $LASTEXITCODE
}
finally {
    Pop-Location
}

if ($exitCode -ne 0) { exit $exitCode }
exit $script:ExitOk
