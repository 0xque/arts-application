$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root 'config\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $Python)) { throw 'Run setup-windows.ps1 first.' }
$Packaging = Join-Path $Root 'packaging'
$Work = Join-Path $Packaging 'work'
$Dist = Join-Path $Packaging 'dist'
$Icon = Join-Path $Work 'arts.ico'
$Svg = Join-Path $Root 'src\arts\resources\arts.svg'
New-Item -ItemType Directory -Force -Path $Work | Out-Null
& $Python (Join-Path $PSScriptRoot 'make-ico.py') $Svg $Icon
if ($LASTEXITCODE -ne 0) { throw 'Application icon generation failed.' }
& $Python -m PyInstaller --distpath $Dist --workpath $Work (Join-Path $Packaging 'ArTs.spec')
if ($LASTEXITCODE -ne 0) { throw 'ArTs packaging failed.' }
Write-Output (Join-Path $Dist 'ArTs\ArTs.exe')
