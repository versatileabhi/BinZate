$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Frontend = Join-Path $Root "frontend"
$Backend = Join-Path $Root "backend"

Push-Location $Frontend
try {
    npm ci
    npm run build
} finally { Pop-Location }

Push-Location $Backend
try {
    .\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm binzate_desktop.spec
} finally { Pop-Location }

$Compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if (-not $Compiler) {
    throw "Inno Setup 6 compiler (ISCC.exe) was not found. Install Inno Setup 6, then rerun this script. The PyInstaller app folder is already at backend\dist\BinZate."
}
& $Compiler.Source (Join-Path $PSScriptRoot "BinZate.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed with exit code $LASTEXITCODE" }
Write-Host "Installer: $(Join-Path $Root 'dist-installer\BinZate-Setup.exe')"
