param([Parameter(Mandatory=$true)][string]$Reviewer, [int]$Port = 8510)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath 'runtime/node_modules/quickjs-emscripten')) {
        Push-Location -LiteralPath 'runtime'
        try { & npm ci --ignore-scripts --no-fund --no-audit; if ($LASTEXITCODE -ne 0) { throw 'CBS runtime installation failed' } }
        finally { Pop-Location }
    }
    & python -m cbs serve --port $Port --reviewer $Reviewer
    if ($LASTEXITCODE -ne 0) { throw 'CBS server exited with an error; see its startup message' }
} finally { Pop-Location }
