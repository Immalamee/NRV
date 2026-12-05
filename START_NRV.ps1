$ErrorActionPreference = 'Stop'

$Root = $PSScriptRoot
if (-not $Root) { $Root = Split-Path -Parent $MyInvocation.MyCommand.Path }
# Native model runtimes must receive the physical model directory, not a
# junction alias. Keep Python, storage and process ownership on the same root.
$rootEntry = Get-Item -LiteralPath $Root
if ($rootEntry.LinkType -in @('Junction','SymbolicLink') -and $rootEntry.Target) {
    $rootTarget = @($rootEntry.Target)[0]
    if (-not [System.IO.Path]::IsPathRooted($rootTarget)) { $rootTarget = Join-Path (Split-Path -Parent $Root) $rootTarget }
    $Root = [System.IO.Path]::GetFullPath($rootTarget)
}
Set-Location -LiteralPath $Root

$LauncherBuild = (Get-Content -LiteralPath (Join-Path $Root 'VERSION') -Raw).Trim()
if ($LauncherBuild -notmatch '^\d+\.\d+\.\d+(?:\.\d+)?$') { throw 'Invalid NRV version in VERSION' }
$logDir = Join-Path $Root 'app\storage\logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$logFile = Join-Path $logDir ("launcher_{0}.log" -f $stamp)

try { Start-Transcript -LiteralPath $logFile -Force | Out-Null } catch { }

function Write-Header([string]$Text) {
    Write-Host ''
    Write-Host ('=' * 72) -ForegroundColor DarkGreen
    Write-Host ('  ' + $Text) -ForegroundColor Green
    Write-Host ('=' * 72) -ForegroundColor DarkGreen
}

function Stop-TranscriptSafe {
    try { Stop-Transcript | Out-Null } catch { }
}

function Pause-OnError([string]$Message, [int]$Code = 1) {
    Write-Host ''
    Write-Host ('[NRV] ERROR: ' + $Message) -ForegroundColor Red
    Write-Host ('[NRV] Log: ' + $logFile) -ForegroundColor Yellow
    Write-Host ''
    Stop-TranscriptSafe
    try { Read-Host 'Press Enter to close' | Out-Null } catch { }
    exit $Code
}

function Test-PythonCandidate {
    param(
        [Parameter(Mandatory=$true)][string]$Exe,
        [string[]]$PrefixArgs = @(),
        [Parameter(Mandatory=$true)][string]$Label
    )

    $existsAsFile = Test-Path -LiteralPath $Exe
    $existsAsCommand = $null -ne (Get-Command $Exe -ErrorAction SilentlyContinue)
    if (-not $existsAsFile -and -not $existsAsCommand) { return $null }

    Write-Host ("[NRV] Checking Python: {0}" -f $Label)

    $probePath = Join-Path $env:TEMP ("nrv_python_probe_{0}.py" -f [guid]::NewGuid().ToString('N'))
    $probe = @'
import os
import sys

print("PYTHON|" + sys.executable)
print("CWD|" + os.getcwd())

try:
    import uvicorn
    print("UVICORN|OK|" + getattr(uvicorn, "__version__", "unknown"))
except Exception as exc:
    print("UVICORN|FAIL|" + repr(exc))
    raise

try:
    from app.main import app
    print("APP_MAIN|OK|" + str(getattr(app, "version", "unknown")))
except Exception as exc:
    print("APP_MAIN|FAIL|" + repr(exc))
    raise

print("PROBE|OK")
'@

    try {
        Set-Content -LiteralPath $probePath -Value $probe -Encoding ASCII
        $invokeArgs = @()
        if ($PrefixArgs) { $invokeArgs += $PrefixArgs }
        $invokeArgs += $probePath

        $oldErrorPreference = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $output = @(& $Exe @invokeArgs 2>&1)
            $rc = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $oldErrorPreference
        }

        foreach ($line in $output) {
            if ($null -ne $line) { Write-Host ('[NRV]   ' + [string]$line) }
        }

        $joined = ($output | ForEach-Object { [string]$_ }) -join "`n"
        if ($rc -eq 0 -and $joined -match 'PROBE\|OK') {
            return [PSCustomObject]@{
                Exe        = $Exe
                PrefixArgs = @($PrefixArgs)
                Label      = $Label
            }
        }

        Write-Host ("[NRV]   rejected, exit code {0}" -f $rc) -ForegroundColor DarkYellow
    }
    catch {
        Write-Host ('[NRV]   rejected: ' + $_.Exception.Message) -ForegroundColor DarkYellow
    }
    finally {
        Remove-Item -LiteralPath $probePath -Force -ErrorAction SilentlyContinue
    }
    return $null
}

function Get-PortOwner([int]$Port) {
    try {
        if (Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue) {
            $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($conn) {
                $proc = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $conn.OwningProcess) -ErrorAction SilentlyContinue
                return [PSCustomObject]@{ Pid=[int]$conn.OwningProcess; Proc=$proc }
            }
        }
    } catch { }
    try {
        $pattern = ":{0}\s+.*LISTENING\s+(\d+)\s*$" -f $Port
        $line = netstat -ano -p tcp | Select-String $pattern | Select-Object -First 1
        if ($line -and $line.Matches.Count -gt 0) {
            $ownerPid = [int]$line.Matches[0].Groups[1].Value
            $proc = Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $ownerPid) -ErrorAction SilentlyContinue
            return [PSCustomObject]@{ Pid=$ownerPid; Proc=$proc }
        }
    } catch { }
    return $null
}

function Is-OldNrvProcess($Owner) {
    if (-not $Owner) { return $false }
    $name = ''
    $cmd = ''
    if ($Owner.Proc) {
        $name = [string]$Owner.Proc.Name
        $cmd = [string]$Owner.Proc.CommandLine
    }
    $rootEscaped = [regex]::Escape($Root)
    # Do not kill unrelated uvicorn services: only our own project process.
    return (($cmd -match $rootEscaped) -and ($name -match 'python|py\.exe|uvicorn'))
}

function Start-BrowserWhenCurrentFrontendReady([string]$BaseUrl) {
    # The old launcher opened '/' as soon as *anything* answered on the port.
    # This watcher verifies both the backend build and the current JS bundle first.
    $escapedBase = $BaseUrl.Replace("'", "''")
    $escapedBuild = $LauncherBuild.Replace("'", "''")
    $watcher = @"
`$base = '$escapedBase'
`$build = '$escapedBuild'
`$ok = `$false
for (`$i = 0; `$i -lt 40; `$i++) {
    try {
        `$health = Invoke-RestMethod -Uri (`$base + '/api/health?launcher=' + `$build) -TimeoutSec 1
        `$js = Invoke-WebRequest -UseBasicParsing -Uri (`$base + '/static/app.js?v=' + `$build) -TimeoutSec 2
        `$html = Invoke-WebRequest -UseBasicParsing -Uri (`$base + '/?launcher=' + `$build) -TimeoutSec 2
        `$backendVersion = [string](`$health.release_version)
        `$jsCurrent = (`$js.Content -match 'initMainHub') -and (`$js.Content -match 'renderAlphaDecaySection') -and (`$js.Content -match 'renderBetaDecaySection')
        `$htmlCurrent = (`$html.Content -match 'nrv-frontend-build') -and (`$html.Content -match ('v=' + [regex]::Escape(`$build)))
        if (`$backendVersion -eq `$build -and `$jsCurrent -and `$htmlCurrent) {
            `$ok = `$true
            break
        }
    } catch { }
    Start-Sleep -Milliseconds 750
}
if (`$ok) {
    `$url = `$base + '/?nrv=' + `$build + '&cachebust=' + [DateTimeOffset]::Now.ToUnixTimeMilliseconds()
    Start-Process `$url
}
"@
    $encodedWatcher = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($watcher))
    try {
        Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -ArgumentList @(
            '-NoLogo','-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand',$encodedWatcher
        ) | Out-Null
    } catch { }
}

Write-Header ('NRV launcher ' + $LauncherBuild)
Write-Host ('[NRV] Project root: ' + $Root)
Write-Host ('[NRV] Log:          ' + $logFile)

$required = @('app\main.py','app\api\routes.py','app\api\beta_routes.py','app\services\beta_decay.py','app\reference_data\beta_snapshot_v1.json','frontend\app.js','frontend\index.html')
foreach ($rel in $required) {
    $fullPath = Join-Path $Root $rel
    if (-not (Test-Path -LiteralPath $fullPath)) {
        Pause-OnError ("This launcher is not in the NRV project root. Missing: {0}" -f $rel) 2
    }
}

$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = $Root
if (-not $env:OLLAMA_MODEL) { $env:OLLAMA_MODEL = 'qwen3.5:9b' }

$candidates = New-Object System.Collections.Generic.List[object]
if ($env:NRV_PYTHON) {
    $candidates.Add([PSCustomObject]@{ Exe=$env:NRV_PYTHON; Args=@(); Label='NRV_PYTHON' })
}
foreach ($rel in @('.venv-nrv\Scripts\python.exe','.venv\Scripts\python.exe','venv\Scripts\python.exe','env\Scripts\python.exe')) {
    $full = Join-Path $Root $rel
    if (Test-Path -LiteralPath $full) {
        $candidates.Add([PSCustomObject]@{ Exe=$full; Args=@(); Label=$rel })
    }
}
$pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
if ($pythonCmd) { $candidates.Add([PSCustomObject]@{ Exe=$pythonCmd.Source; Args=@(); Label='system python.exe' }) }
$pyCmd = Get-Command py.exe -ErrorAction SilentlyContinue
if ($pyCmd) { $candidates.Add([PSCustomObject]@{ Exe=$pyCmd.Source; Args=@('-3'); Label='py -3' }) }
if ($candidates.Count -eq 0) { Pause-OnError 'Python was not found.' 3 }

$selected = $null
foreach ($candidate in $candidates) {
    $selected = Test-PythonCandidate -Exe $candidate.Exe -PrefixArgs $candidate.Args -Label $candidate.Label
    if ($selected) { break }
}
if (-not $selected) { Pause-OnError 'No usable Python environment found.' 4 }

Write-Host ('[NRV] Selected:   ' + $selected.Label) -ForegroundColor Green
Write-Host ('[NRV] Executable: ' + $selected.Exe)

# A portable local runtime can serve the configured model without a global install.
if (-not $env:OLLAMA_BASE_URL -or $env:OLLAMA_BASE_URL -eq 'http://127.0.0.1:11434') {
    $ollamaRuntime = Join-Path $Root 'tools\ollama-runtime\ollama.exe'
    if (Test-Path -LiteralPath $ollamaRuntime) {
        $ollamaReady = $false
        try { $null = Invoke-RestMethod 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; $ollamaReady = $true } catch { }
        if (-not $ollamaReady) {
            $env:OLLAMA_MODELS = Join-Path $Root 'tools\ollama-runtime\models'
            Start-Process -FilePath $ollamaRuntime -ArgumentList 'serve' -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logDir 'ollama-out.log') -RedirectStandardError (Join-Path $logDir 'ollama-err.log') | Out-Null
            Write-Host '[NRV] Started portable Ollama. Model status is available in /api/llm/status.'
        }
    }
}

$isKiosk = $env:NRV_KIOSK -eq '1'
$port = if ($isKiosk) { 18080 } else { 8000 }
$owner = Get-PortOwner $port
if ($isKiosk -and $owner) {
    Pause-OnError 'Kiosk port 18080 is already occupied. No existing process was stopped.' 5
}
if ($owner) {
    $cmdline = if ($owner.Proc) { [string]$owner.Proc.CommandLine } else { '' }
    Write-Host ("[NRV] Port {0} is busy. PID={1}" -f $port,$owner.Pid) -ForegroundColor Yellow
    if ($cmdline) { Write-Host ('[NRV] Process: ' + $cmdline) -ForegroundColor DarkYellow }
    if (Is-OldNrvProcess $owner) {
        Write-Host '[NRV] Old NRV/uvicorn process detected. Stopping it...' -ForegroundColor Yellow
        try {
            Stop-Process -Id $owner.Pid -Force -ErrorAction Stop
            Start-Sleep -Milliseconds 900
        } catch {
            Write-Host ('[NRV] Could not stop PID ' + $owner.Pid + ': ' + $_.Exception.Message) -ForegroundColor Yellow
        }
    }
}

if (Get-PortOwner $port) {
    $freePort = $null
    foreach ($candidatePort in 8001..8010) {
        if (-not (Get-PortOwner $candidatePort)) { $freePort = $candidatePort; break }
    }
    if ($null -eq $freePort) { Pause-OnError 'Ports 8000-8010 are all occupied.' 5 }
    $port = $freePort
    Write-Host ("[NRV] Port 8000 belongs to another application. NRV will use {0}." -f $port) -ForegroundColor Yellow
}

$baseUrl = "http://127.0.0.1:{0}" -f $port
if ($env:NRV_OPEN_BROWSER -ne '0') { Start-BrowserWhenCurrentFrontendReady -BaseUrl $baseUrl }

Write-Header 'Starting CURRENT NRV backend + CURRENT frontend'
Write-Host ('[NRV] URL: ' + $baseUrl) -ForegroundColor Cyan
Write-Host ('[NRV] Expected build: ' + $LauncherBuild) -ForegroundColor Cyan
Write-Host '[NRV] Browser will open only after the current hub/alpha/beta JS bundle is visible.'
Write-Host '[NRV] Keep this window open while NRV is running.'
Write-Host '[NRV] Stop the server with Ctrl+C.'
Write-Host ''

$serverArgs = @()
if ($selected.PrefixArgs) { $serverArgs += $selected.PrefixArgs }
$asgiApp = if ($isKiosk) { 'app.kiosk:app' } else { 'app.main:app' }
$serverArgs += @('-m','uvicorn',$asgiApp,'--no-proxy-headers','--host','127.0.0.1','--port',[string]$port,'--timeout-graceful-shutdown','5')

$exitCode = 0
try {
    & $selected.Exe @serverArgs
    $exitCode = $LASTEXITCODE
} catch {
    Write-Host ('[NRV] Failed to start server: ' + $_.Exception.Message) -ForegroundColor Red
    $exitCode = 10
}

Write-Host ''
if ($exitCode -in @(0, 130, -1073741510)) {
    $exitCode = 0
    Write-Host '[NRV] Server stopped normally.' -ForegroundColor Yellow
} else {
    Write-Host ('[NRV] Server stopped with error code ' + $exitCode + '.') -ForegroundColor Red
    Write-Host ('[NRV] Log: ' + $logFile) -ForegroundColor Yellow
}
Stop-TranscriptSafe
if ($exitCode -ne 0) { try { Read-Host 'Press Enter to close' | Out-Null } catch { } }
exit $exitCode
