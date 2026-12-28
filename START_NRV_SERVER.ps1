param(
    [int]$Port = 18181,
    [string]$Root = "$PSScriptRoot\server-data",
    [switch]$PrepareReferences
)
$ErrorActionPreference = 'Stop'
$settings = @{
    NRV_SERVER_ROOT = [IO.Path]::GetFullPath($Root)
    NRV_SERVER_PORT = "$Port"
    NRV_PREPARE_REFERENCES = [string][int]$PrepareReferences.IsPresent
}
$previous = @{}
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name)
        [Environment]::SetEnvironmentVariable($name, $settings[$name])
    }
    & "$PSScriptRoot\.venv-nrv\Scripts\python.exe" "$PSScriptRoot\run.py" --server
    $code = $LASTEXITCODE
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name])
    }
}
exit $code
