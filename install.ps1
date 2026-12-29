$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    python -m venv .venv
    if ($LASTEXITCODE) { throw "Python environment setup failed" }
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
    npm.cmd ci
    if ($LASTEXITCODE) { throw "Frontend dependency installation failed" }
    npm.cmd run build
    if ($LASTEXITCODE) { throw "Frontend build failed" }
    Write-Host "Ready. Run .\tokenshare.cmd"
} finally {
    Pop-Location
}
