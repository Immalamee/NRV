$ErrorActionPreference = 'Stop'

$Root = $PSScriptRoot
if (-not $Root) { $Root = Split-Path -Parent $MyInvocation.MyCommand.Path }
# Для OpticMod нужен физический путь к модели
$rootEntry = Get-Item -LiteralPath $Root
if ($rootEntry.LinkType -in @('Junction','SymbolicLink') -and $rootEntry.Target) {
    $rootTarget = @($rootEntry.Target)[0]
    if (-not [System.IO.Path]::IsPathRooted($rootTarget)) { $rootTarget = Join-Path (Split-Path -Parent $Root) $rootTarget }
    $Root = [System.IO.Path]::GetFullPath($rootTarget)
}
Set-Location -LiteralPath $Root
$env:NRV_STORAGE_ROOT = Join-Path $Root 'app\storage'
$env:NRV_JOBS_ROOT = Join-Path $env:NRV_STORAGE_ROOT 'jobs'
$env:NRV_OPTICMOD_HOME = $Root
$env:NRV_ORIGINAL_WORK_ROOT = Join-Path $env:NRV_STORAGE_ROOT 'original_nrv'
$env:NRV_ORIGINAL_CONFIG = ''
if (-not $env:NRV_CALCULATOR_IMPORT) { $env:NRV_CALCULATOR_IMPORT = 'local' }
if (-not $env:NRV_CALCULATOR_IMAGE) { $env:NRV_CALCULATOR_IMAGE = 'nrv-calculator-runner:local' }
if (-not $env:NRV_CALCULATOR_DESKTOP_SETUP) { $env:NRV_CALCULATOR_DESKTOP_SETUP = '1' }
if (-not $env:OLLAMA_BASE_URL) { $env:OLLAMA_BASE_URL = 'http://127.0.0.1:11434' }

$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = $Root
if (-not $env:OLLAMA_MODEL) { $env:OLLAMA_MODEL = 'qwen3.5:9b' }

$logDir = Join-Path $env:NRV_STORAGE_ROOT 'logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$logFile = Join-Path $logDir ("launcher_{0}_{1}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss'), $PID)
$python = Join-Path $Root '.venv-nrv\Scripts\python.exe'
$logging = $false
try {
    try {
        Start-Transcript -LiteralPath $logFile -Force | Out-Null
        $logging = $true
    } catch {
        Write-Warning $_.Exception.Message
    }
    if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw "Python environment missing at $python. See README.md."
    }
    & $python -u run.py --desktop
    $code = $LASTEXITCODE
    if ($code -in @(130, -1073741510)) { $code = 0 }
} finally {
    if ($logging) { Stop-Transcript | Out-Null }
}
exit $code
