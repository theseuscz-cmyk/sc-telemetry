# Zapne lokální telemetrii Star Citizen (LIVE 4.10) pro tvůj uživatelský účet.
# Stačí spustit jednou. Pak úplně zavři RSI Launcher (i z lišty u hodin) a spusť ho znovu.
[Environment]::SetEnvironmentVariable("GRPC_CLIENT_SERVER_ENABLED", "true", "User")
Write-Host "Hotovo: GRPC_CLIENT_SERVER_ENABLED=true. Restartuj RSI Launcher a spust hru."
