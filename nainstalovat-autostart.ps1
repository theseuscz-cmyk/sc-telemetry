# Přidá SC Telemetry do automatického spuštění po přihlášení do Windows a rovnou ji spustí.
# Odebrání: smaž zástupce "SC Telemetry" ve složce Po spuštění (Win+R -> shell:startup).
$root    = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$script  = Join-Path $root "tray.py"
$lnk     = Join-Path ([Environment]::GetFolderPath("Startup")) "SC Telemetry.lnk"

$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath       = $pythonw
$s.Arguments        = "`"$script`""
$s.WorkingDirectory = $root
$s.Description      = "SC Telemetry – aUEC bilance"
$s.Save()

# Telemetrie ve hře (LIVE 4.10) – proměnná prostředí pro RSI Launcher
[Environment]::SetEnvironmentVariable("GRPC_CLIENT_SERVER_ENABLED", "true", "User")

Start-Process -FilePath $pythonw -ArgumentList "`"$script`"" -WorkingDirectory $root
Write-Host "Hotovo. SC Telemetry se spouští s Windows a teď už běží (ikona v liště u hodin)."
Write-Host "Pokud RSI Launcher běží, úplně ho zavři a spusť znovu, aby převzal nastavení telemetrie."
