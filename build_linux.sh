#!/usr/bin/env bash
# Baut das Linux-Binary dist/Metis mit PyInstaller.
set -euo pipefail

cd "$(dirname "$0")"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR=".venv"

if [ ! -x "${VENV_DIR}/bin/python" ]; then
    echo "[Metis] Erzeuge virtuelle Umgebung in ${VENV_DIR} ..."
    "${PYTHON_BIN}" -m venv "${VENV_DIR}"
else
    echo "[Metis] Verwende vorhandene virtuelle Umgebung ${VENV_DIR}"
fi

# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"

python - <<'EOF'
import sys
if sys.version_info < (3, 11):
    sys.exit(f"[Metis] Python 3.11+ erforderlich, gefunden: {sys.version.split()[0]}")
EOF

echo "[Metis] Installiere Abhängigkeiten ..."
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo "[Metis] Starte PyInstaller ..."
pyinstaller --noconfirm --onefile --windowed --name Metis main.py

echo "[Metis] Fertig: dist/Metis"
