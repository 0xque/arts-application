param([string]$Wheelhouse)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root 'config\.venv'
$Python = Join-Path $Venv 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $Python)) {
    & py -3 -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw 'Create a venv with a supported Python 3 installation.' }
}
$InstallOptions = @()
if ($Wheelhouse) {
    $WheelhousePath = (Resolve-Path -LiteralPath $Wheelhouse).Path
    $InstallOptions += @('--no-index', '--find-links', $WheelhousePath)
}
$Requirements = Join-Path $Root 'config\requirements-dev.txt'
& $Python -m pip install @InstallOptions -r $Requirements
if ($LASTEXITCODE -ne 0) { throw 'The virtual environment could not install the requirements.' }
