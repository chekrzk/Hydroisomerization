$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (!$env:HYDRO_SOLVER -and !(Test-Path '..\build\Hydroiso\engine\hydroiso_v1.exe')) {
        & .\build.ps1
    }
    go run ./cmd/dev
    if ($LASTEXITCODE -ne 0) { throw "Development server stopped ($LASTEXITCODE)" }
} finally { Pop-Location }
