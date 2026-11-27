"""Einstiegspunkt von Metis – BI ETL & SCD Workbench.

Start:      python main.py
Selbsttest: python main.py --smoke-test   (ohne Splash, temporäre Datenbank, Exit-Code 0/1)
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from src.config import APP_NAME, APP_VERSION, DB_FILENAME, EXPORT_DIRNAME, ORGANIZATION_NAME, SPLASH_DURATION_MS
from src.database import TABLE_FACT, TABLE_PRODUCT
from src.etl_engine import validate_warehouse
from src.testdata import BATCH_T3, BATCHES
from src.ui.about_dialog import AboutDialog
from src.ui.main_window import MainWindow
from src.ui.splash import MetisSplash, render_logo_pixmap
from src.ui.styles import apply_theme

SMOKE_TEST_FLAG = "--smoke-test"


def _log(message: str) -> None:
    """Konsolenausgabe, die auch in PyInstaller-``--windowed``-Builds (ohne stdout) sicher ist."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(message + "\n")
    except UnicodeEncodeError:
        stream.write(message.encode("ascii", "replace").decode("ascii") + "\n")
    stream.flush()


def create_application(argv: list[str]) -> QApplication:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(APP_VERSION)
    QApplication.setOrganizationName(ORGANIZATION_NAME)
    app = QApplication(argv)
    apply_theme(app)
    app.setWindowIcon(QIcon(render_logo_pixmap(256)))
    return app


def run_smoke_test(app: QApplication) -> int:
    """Automatischer End-to-End-Test der GUI (z. B. in CI mit ``QT_QPA_PLATFORM=offscreen``)."""
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="metis_smoke_") as temp_dir:
        base = Path(temp_dir)
        splash = MetisSplash(200)
        splash.start()
        app.processEvents()
        if splash.grab().isNull():
            failures.append("Splash Screen konnte nicht gerendert werden")
        splash.close()

        window = MainWindow(base / DB_FILENAME, base / EXPORT_DIRNAME)
        window.show()
        app.processEvents()

        results = window.execute_batches(list(BATCHES), "Smoke-Test T1 → T3")
        if len(results) != 3 or any(result.warnings for result in results):
            failures.append("Standard-Batches T1–T3 nicht fehlerfrei geladen")
        if window.db.row_count(TABLE_PRODUCT) != 8 or window.db.row_count(TABLE_FACT) != 12:
            failures.append("Unerwartete Zeilenzahlen nach T1–T3 (erwartet 8 Produktversionen, 12 Fakten)")

        rerun = window.execute_batches([BATCH_T3], "Smoke-Test Idempotenz T3")
        if not rerun or rerun[0].total("rows_inserted") or rerun[0].total("rows_updated"):
            failures.append("Erneutes Laden von T3 war nicht idempotent")

        staging = window.staging_tab
        staging.entity_select.setCurrentIndex(1)
        staging.batch_date.setDate(QDate(2026, 12, 1))
        staging.product_bk.setEditText("PROD-2001")
        staging.product_price.setValue(279.0)
        adhoc = window.execute_batches([staging.build_adhoc_batch()], "Smoke-Test Ad-hoc")
        if not adhoc or adhoc[0].total("rows_expired") != 1:
            failures.append("Ad-hoc-Preisänderung hat keine neue SCD-2-Version erzeugt")

        for index in range(window.tabs.count()):
            window.tabs.setCurrentIndex(index)
            app.processEvents()
        if window.model_tab.diagram.grab().isNull():
            failures.append("Star-Schema-Diagramm konnte nicht gerendert werden")

        about = AboutDialog(window)
        about.show()
        app.processEvents()
        about.close()

        written = window.exporter.export_all(base / EXPORT_DIRNAME)
        if len(written) < 9 or any(not path.exists() or path.stat().st_size == 0 for path in written):
            failures.append("Export unvollständig")

        failed_checks = [check.name for check in validate_warehouse(window.db) if not check.passed]
        failures.extend(f"Validierung verletzt: {name}" for name in failed_checks)
        window.close()
        app.processEvents()

    if failures:
        for failure in failures:
            _log(f"[FEHLER] {failure}")
        return 1
    _log(f"[OK] {APP_NAME} v{APP_VERSION} Smoke-Test bestanden ({len(written)} Exportdateien).")
    return 0


def main() -> int:
    args = sys.argv[1:]
    smoke_test = SMOKE_TEST_FLAG in args
    qt_args = [sys.argv[0], *[arg for arg in args if arg != SMOKE_TEST_FLAG]]
    app = create_application(qt_args)
    if smoke_test:
        return run_smoke_test(app)

    splash = MetisSplash(SPLASH_DURATION_MS)
    splash.start()
    app.processEvents()
    window = MainWindow()

    def show_main_window() -> None:
        window.show()
        splash.finish(window)
        window.raise_()
        window.activateWindow()

    splash.completed.connect(show_main_window)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
