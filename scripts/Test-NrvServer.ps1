[CmdletBinding()]
param(
    [ValidateSet('S01','S02','S03','S04','S05','S06','S07','All')]
    [string]$Stage = 'All'
)
$ErrorActionPreference = 'Stop'
$dev = Split-Path -Parent $PSScriptRoot
$python = Join-Path $dev '.venv-nrv\Scripts\python.exe'
$root = Join-Path $dev ('test-results\server\' + [guid]::NewGuid().ToString('N').Substring(0,12))
$vars = @{
    NRV_SERVER_TEST = '1'
    NRV_SERVER_ROOT = $root
    NRV_STORAGE_ROOT = "$root\storage"
    NRV_JOBS_ROOT = "$root\jobs"
    NRV_ORIGINAL_WORK_ROOT = "$root\native"
    NRV_PROFILE = 'server'
    NRV_OPEN_BROWSER = '0'
    NRV_SERVER_PORT = '18181'
    NRV_SERVER_HOST = '127.0.0.1'
    NRV_SERVER_HOSTS = $null
    NRV_OPTICMOD_HOME = $dev
    NRV_LLM_ENABLED = '0'
    NRV_TEST_CPU = $(if ($Stage -in 'All','S07') {'1'} else {'0'})
    NRV_PREPARE_REFERENCES = '0'
    NRV_JOB_WORKERS = '2'
    NRV_JOB_TIMEOUT = '1800'
    NRV_WAIT_PER_OWNER = '3'
    NRV_WAIT_TOTAL = '30'
    NRV_IDLE_SECONDS = '86400'
    NRV_SESSION_SECONDS = '604800'
    NRV_RETENTION_SECONDS = '2592000'
    NRV_RATE_MINUTE = '60'
    NRV_MAX_BODY = '11534336'
    NRV_SECURE = '0'
    NRV_JOB_OWNER = $null
    NRV_ALLOWED_CALCULATORS = $null
    PYTHONPATH = $dev
    PYTHONUTF8 = '1'
    TEMP = "$root\temp"
    TMP = "$root\temp"
}
$previous = @{}
New-Item -ItemType Directory -Path "$root\temp" | Out-Null
Write-Host "NRV $Stage  $root"
Push-Location $dev
try {
    foreach ($name in $vars.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        if ($null -eq $vars[$name]) {
            Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue
        } else {
            [Environment]::SetEnvironmentVariable($name, $vars[$name])
        }
    }
    & $python -m scripts.setup_reference_data --reference-only
    if ($LASTEXITCODE) { throw 'Reference preparation failed' }
    $selection = @()
    if ($Stage -ne 'All') { $selection = @('-k', $Stage.ToLowerInvariant()) }
    & $python -m pytest tests/test_server.py -v --tb=short "--junitxml=$root\pytest.xml" @selection
    if ($LASTEXITCODE) { throw 'API checks failed' }
    if (([xml](Get-Content "$root\pytest.xml" -Raw)).SelectNodes('//skipped').Count) {
        throw 'Mandatory checks skipped'
    }
    & $python -m scripts.server_browser
    if ($LASTEXITCODE) { throw 'Browser or runtime check failed' }
    Write-Host "PASS $Stage  $root"
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
    Pop-Location
}
