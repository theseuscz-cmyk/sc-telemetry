"""Kde jsou soubory aplikace a kde uživatelská data.

RES  – soubory aplikace jen pro čtení (web, gen, assets). Pod PyInstallerem rozbalené v sys._MEIPASS.
DATA – uživatelská data (databáze, log, profil okna, cache). Při běhu ze zdrojáků složka data/ vedle kódu,
       v nainstalované verzi %LOCALAPPDATA%\\SC Telemetry (instalační složka v Program Files není zapisovatelná).
"""
import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
SRC = Path(__file__).resolve().parent
RES = Path(getattr(sys, "_MEIPASS", SRC))
DATA = (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "SC Telemetry") if FROZEN else SRC / "data"
