# Sestaví instalátor: dist\SC-Telemetry-Setup-<verze>.exe
# Potřebuje: .venv s requirements.txt + pyinstaller, Inno Setup 6.
# Do balíčku jde jen kód, web, gen a assets – nikdy složka data\ (osobní data).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
$version = (Get-Content (Join-Path $root "VERSION") -Raw).Trim()

& $py installer\make_icon.py build\icon.ico
if ($LASTEXITCODE) { throw "ikona" }

& $py -m PyInstaller --noconfirm --clean --windowed --onedir `
    --name "SC Telemetry" --icon "$root\build\icon.ico" `
    --paths "$root\gen" `
    --add-data "$root\web;web" --add-data "$root\assets;assets" --add-data "$root\VERSION;." `
    --add-data "$root\proto\LICENSE-RSI.txt;licenses" --add-data "$root\proto\NOTICE-RSI.txt;licenses" `
    --distpath dist --workpath build\pyinstaller --specpath build `
    tray.py
if ($LASTEXITCODE) { throw "PyInstaller" }

# pojistka: v balíčku nesmí být nic ze složky data\
$leak = Get-ChildItem "dist\SC Telemetry" -Recurse -Include *.sqlite, tray.log, schema_check.json -ErrorAction SilentlyContinue
if ($leak) { throw "V balíčku jsou uživatelská data: $($leak.FullName -join ', ')" }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 nenalezen (winget install JRSoftware.InnoSetup)" }
& $iscc /Qp "/DAppVer=$version" installer\setup.iss
if ($LASTEXITCODE) { throw "Inno Setup" }
Write-Host "Hotovo: dist\SC-Telemetry-Setup-$version.exe"
