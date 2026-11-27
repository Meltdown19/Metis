@echo off
REM Baut das Windows-Executable dist\Metis.exe mit PyInstaller.
setlocal
cd /d "%~dp0"

set "VENV_DIR=.venv"

if exist "%VENV_DIR%\Scripts\python.exe" (
    echo [Metis] Verwende vorhandene virtuelle Umgebung %VENV_DIR%
) else (
    echo [Metis] Erzeuge virtuelle Umgebung in %VENV_DIR% ...
    py -3 -m venv "%VENV_DIR%" 2>nul || python -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [Metis] FEHLER: Python 3.11+ wurde nicht gefunden.
        exit /b 1
    )
)

call "%VENV_DIR%\Scripts\activate.bat"

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo [Metis] FEHLER: Python 3.11+ erforderlich.
    exit /b 1
)

echo [Metis] Installiere Abhaengigkeiten ...
python -m pip install --upgrade pip || exit /b 1
python -m pip install -r requirements.txt || exit /b 1

echo [Metis] Starte PyInstaller ...
pyinstaller --noconfirm --onefile --windowed --name Metis main.py || exit /b 1

echo [Metis] Fertig: dist\Metis.exe
endlocal
