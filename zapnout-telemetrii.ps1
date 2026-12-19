# ZASTARALÉ (hra 4.x). Od Star Citizen 5.0 se telemetrie zapíná ve hře: Options -> Comms, FOIP, VR & Head Tracking
# -> Game Telemetry, a heslo z Game Telemetry Passphrase se zadá do aplikace. Skript zůstává jen pro starší verze.
# Zapne lokální telemetrii Star Citizen (LIVE 4.10) pro tvůj uživatelský účet.
# Stačí spustit jednou. Pak úplně zavři RSI Launcher (i z lišty u hodin) a spusť ho znovu.
[Environment]::SetEnvironmentVariable("GRPC_CLIENT_SERVER_ENABLED", "true", "User")
Write-Host "Hotovo: GRPC_CLIENT_SERVER_ENABLED=true. Restartuj RSI Launcher a spust hru."
