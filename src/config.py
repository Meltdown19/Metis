"""Zentrale Konfiguration von Metis.

Alle Versions-, Pfad- und Metadaten werden ausschließlich hier gepflegt.
Die Pfadermittlung ist PyInstaller-sicher: Im kompilierten Zustand liegt die
Datenbank neben der ausführbaren Datei und niemals im temporären
``_MEIPASS``-Entpackordner.
"""

from __future__ import annotations

import platform
import sqlite3
import sys
from pathlib import Path
from typing import Final

APP_NAME: Final[str] = "Metis"
APP_FULL_NAME: Final[str] = "Metis – BI ETL & SCD Workbench"
APP_SUBTITLE: Final[str] = "Business Intelligence ETL & Slowly Changing Dimensions Workbench"
APP_VERSION: Final[str] = "1.0.0"
APP_PURPOSE: Final[str] = (
    "Prototypische Umsetzung von ETL-Prozessen für Slowly Changing Dimensions "
    "(Typ 1, 2 und 3)."
)
COURSE_MODULE: Final[str] = "Business Intelligence (IWBI02)"
ORGANIZATION_NAME: Final[str] = "Metis"
REPOSITORY_URL: Final[str] = "https://github.com/Meltdown19/Metis"

SPLASH_DURATION_MS: Final[int] = 5000

DB_FILENAME: Final[str] = "metis_dwh.db"
EXPORT_DIRNAME: Final[str] = "exports"

#: Offenes Gültigkeitsende für aktuelle SCD-Typ-2-Versionen.
HIGH_DATE: Final[str] = "9999-12-31"


def resolve_base_dir() -> Path:
    """Liefert das Arbeitsverzeichnis für Datenbank und Exporte.

    * Kompiliert (PyInstaller): Ordner der ausführbaren Datei.
    * Entwicklungsmodus: Projekt-Stammverzeichnis (Elternordner von ``src``).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR: Final[Path] = resolve_base_dir()
DB_PATH: Final[Path] = BASE_DIR / DB_FILENAME
EXPORT_DIR: Final[Path] = BASE_DIR / EXPORT_DIRNAME


def pyside_version() -> str:
    """PySide6-Version oder Hinweis, falls PySide6 nicht installiert ist."""
    try:
        import PySide6
    except ImportError:
        return "nicht installiert"
    return str(PySide6.__version__)


def runtime_environment() -> dict[str, str]:
    """Dynamisch ermittelte Laufzeitumgebung (für About-Dialog und Berichte)."""
    return {
        "Metis-Version": APP_VERSION,
        "Python": platform.python_version(),
        "PySide6": pyside_version(),
        "SQLite": sqlite3.sqlite_version,
        "Betriebssystem": f"{platform.system()} {platform.release()}",
        "Architektur": platform.machine() or "unbekannt",
        "Ausführungsmodus": (
            "kompiliert (PyInstaller)" if getattr(sys, "frozen", False) else "Entwicklung (python main.py)"
        ),
    }
