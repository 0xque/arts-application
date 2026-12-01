param([string]$Project)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root 'config\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $Python)) { throw 'Run setup-windows.ps1 first.' }
$Launcher = Join-Path $PSScriptRoot 'launch.py'
if ($Project) {
    & $Python $Launcher $Project
} else {
    & $Python $Launcher
}
exit $LASTEXITCODE
