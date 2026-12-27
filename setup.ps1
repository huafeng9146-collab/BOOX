# BOOX, Windows x64 / CPython 3.13. By default only prepares the local environment.
param([switch]$Register, [switch]$Test)
$ErrorActionPreference = "Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) {
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            & py.exe -3.13 -m venv .venv
        } else {
            & python.exe -m venv .venv
        }
        if ($LASTEXITCODE -ne 0) { throw "CPython 3.13 x64 is required." }
    }
    & $python -c "import sys; assert sys.version_info[:2]==(3,13) and sys.maxsize>2**32, 'CPython 3.13 x64 required'"
    if ($LASTEXITCODE -ne 0) { throw "Invalid interpreter." }
    if (-not (Get-Command ffmpeg.exe -ErrorAction SilentlyContinue) -or -not (Get-Command ffprobe.exe -ErrorAction SilentlyContinue)) {
        throw "FFmpeg and ffprobe must be on PATH."
    }
    $source = @()
    if (Test-Path -LiteralPath ".wheels") { $source = @("--no-index","--find-links=.wheels") }
    & $python -m pip install --disable-pip-version-check @source -r requirements.lock
    if ($LASTEXITCODE -ne 0) { throw "Dependency install failed." }
    & $python -m pip check
    if ($LASTEXITCODE -ne 0) { throw "Dependency check failed." }
    if ($Test) {
        & $python -X utf8 -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw "Self-test failed." }
    }
    if ($Register) {
        $entry = Join-Path $PSScriptRoot 'run.py'
        $configRoot = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
        $configFile = Join-Path $configRoot "config.toml"
        if ((Test-Path -LiteralPath $configFile) -and (Select-String -LiteralPath $configFile -Pattern '^\s*\[mcp_servers\.BOOX\]' -Quiet)) {
            Write-Output "Existing BOOX registration preserved. Run codex mcp get BOOX to inspect."
        } else {
            & codex mcp add BOOX --env PYTHONUTF8=1 -- $python -B $entry
            if ($LASTEXITCODE -ne 0) { throw "Codex registration failed." }
        }
    }
    Write-Output "BOOX is ready."
} finally {
    Pop-Location
}
