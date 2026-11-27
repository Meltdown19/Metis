"""About-/Hilfe-Dialog mit Versionsinfo, Bedienungsanleitung und SCD-Kurzreferenz."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_FULL_NAME, APP_PURPOSE, APP_VERSION, COURSE_MODULE, REPOSITORY_URL, runtime_environment
from src.ui.splash import render_logo_pixmap
from src.ui.styles import EMERALD, SKY, TEXT_MUTED

SCD_REFERENCE_HEADERS: Final[tuple[str, ...]] = ("Kriterium", "SCD Typ 1", "SCD Typ 2", "SCD Typ 3")

SCD_REFERENCE_ROWS: Final[tuple[tuple[str, str, str, str], ...]] = (
    (
        "Tabelle in Metis",
        "dim_customer_scd1",
        "dim_product_scd2",
        "dim_store_scd3",
    ),
    (
        "Überwachte Attribute",
        "customer_name, email, city",
        "category, unit_price (SHA-256 row_hash)",
        "current_region",
    ),
    (
        "Änderungsregel",
        "UPDATE überschreibt den bestehenden Datensatz; updated_at = Stichtag.",
        "Aktive Version schließen (valid_to = Stichtag, is_current = 0) und neue Version "
        "(version + 1, valid_to = 9999-12-31, is_current = 1) einfügen.",
        "current_region → previous_region verschieben, neuen Wert in current_region "
        "schreiben, region_changed_at = Stichtag.",
    ),
    (
        "Schlüsselstrategie",
        "1 Surrogate Key je Business Key (customer_bk UNIQUE).",
        "Mehrere Surrogate Keys je Business Key; (product_bk, version) eindeutig, "
        "genau eine Zeile mit is_current = 1.",
        "1 Surrogate Key je Business Key (store_bk UNIQUE).",
    ),
    (
        "Historie",
        "Keine – alter Wert geht verloren.",
        "Vollständig und zeitpunktgenau (valid_from / valid_to).",
        "Nur der direkte Vorwert; ältere Werte gehen verloren.",
    ),
    (
        "Bindung der Fakten",
        "Fakten zeigen immer den aktuellen Stand.",
        "Fakten verweisen auf die zum order_date gültige Version.",
        "Fakten zeigen aktuellen und vorherigen Wert (Parallelsicht).",
    ),
    (
        "Vorteile",
        "Einfach, speichersparend, keine Zusatzlogik bei Abfragen.",
        "Revisionssichere Historie, korrekte historische Auswertungen.",
        "Einfacher Vorher-/Nachher-Vergleich ohne Zeilenwachstum.",
    ),
    (
        "Nachteile",
        "Historische Berichte werden rückwirkend verfälscht.",
        "Zeilenwachstum, komplexere Lade- und Abfragelogik.",
        "Nur eine Änderungsstufe, starre Struktur (Zusatzspalten).",
    ),
    (
        "Typischer Einsatz",
        "Korrekturen, Kontaktdaten, nicht berichtsrelevante Attribute.",
        "Preise, Kategorien, Vertragskonditionen.",
        "Reorganisationen (z. B. Vertriebsregionen) mit Bedarf an Alt/Neu-Sicht.",
    ),
)

HELP_HTML: Final[str] = f"""
<h2 style="color:{SKY};">Bedienungsanleitung</h2>
<ol style="line-height:150%;">
  <li><b>Datenbank initialisieren</b><br>
      Beim Start legt Metis die SQLite-Datei <code>metis_dwh.db</code> neben der Anwendung an
      und erzeugt das Star Schema (Tab&nbsp;1). Über <i>DB zurücksetzen</i> wird jederzeit ein
      leerer Ausgangszustand hergestellt.</li>
  <li><b>Batches T1 → T2 → T3 ausführen</b><br>
      Die Buttons <i>Batch T1/T2/T3 laden</i> spielen die Staging-Daten aus Tab&nbsp;2 in das
      Data Warehouse ein. <i>Alle Batches (T1 → T3)</i> führt die drei Ladezyklen nacheinander aus.
      Ein erneuter Lauf desselben Batches ist idempotent und erzeugt keine Duplikate.
      Eigene Szenarien lassen sich in Tab&nbsp;2 über das Formular <i>Ad-hoc-Änderung</i> einspeisen.</li>
  <li><b>Veränderungen in Tab&nbsp;3 und Tab&nbsp;4 prüfen</b><br>
      Tab&nbsp;3 zeigt die Zieltabellen mit Statusfarben:
      <span style="color:#6EE7B7;">grün = INSERT</span>,
      <span style="color:#FCD34D;">amber = UPDATE (SCD&nbsp;1)</span>,
      <span style="color:#7DD3FC;">blau = UPDATE (SCD&nbsp;3)</span>,
      <span style="color:#94A3B8;">grau = historisiert (SCD&nbsp;2, is_current&nbsp;=&nbsp;0)</span>.
      Tab&nbsp;4 stellt den Stand vor und nach dem letzten Lauf gegenüber und zeigt das
      Audit-Log mit Laufzeiten in Millisekunden sowie die fachlichen Validierungsprüfungen.</li>
  <li><b>Ergebnisse für den Projektbericht exportieren</b><br>
      Tab&nbsp;5 zeigt eine Live-Vorschau des Markdown-Berichts. Über <i>Exportieren...</i>
      oder die Buttons in Tab&nbsp;5 entstehen Markdown-, HTML-, CSV- und SQL-Dateien
      (Standardordner <code>exports/</code>).</li>
</ol>
<h3 style="color:{EMERALD};">Hinweise</h3>
<ul style="line-height:150%;">
  <li>Der Stichtag eines Batches ist der Gültigkeitsbeginn der gelieferten Stammdaten.</li>
  <li>Lieferungen mit einem Stichtag vor dem letzten Änderungsdatum werden als veraltet
      abgewiesen und im Audit-Log (<code>sql_summary</code>) vermerkt.</li>
  <li>Der Verkauf <code>ORD-T3-001</code> ist ein <i>Late Arriving Fact</i>: Er wird mit T3
      geliefert, aber an die am Auftragsdatum gültige Produktversion 2 gebunden.</li>
</ul>
"""


class AboutDialog(QDialog):
    """Dialog mit den Tabs *Über Metis*, *Hilfe & Bedienungsanleitung* und *SCD-Kurzreferenz*."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About / Hilfe – {APP_FULL_NAME}")
        self.setModal(True)
        self.resize(900, 640)

        tabs = QTabWidget()
        tabs.addTab(self._build_about_tab(), "Über Metis")
        tabs.addTab(self._build_help_tab(), "Hilfe & Bedienungsanleitung")
        tabs.addTab(self._build_reference_tab(), "SCD-Kurzreferenz")

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)

        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(buttons)

    @staticmethod
    def open_repository() -> None:
        QDesktopServices.openUrl(QUrl(REPOSITORY_URL))

    def _build_about_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(render_logo_pixmap(150))
        logo.setFixedSize(150, 150)
        header.addWidget(logo)

        titles = QVBoxLayout()
        name = QLabel(APP_FULL_NAME)
        name.setObjectName("AppTitle")
        name.setStyleSheet("font-size: 18pt; letter-spacing: 1px;")
        version = QLabel(f"Version {APP_VERSION}")
        version.setObjectName("DbBadge")
        version.setFixedWidth(version.sizeHint().width() + 24)
        purpose = QLabel(APP_PURPOSE)
        purpose.setWordWrap(True)
        module = QLabel(f"Wissenschaftlicher Projektbericht · Modul {COURSE_MODULE}")
        module.setObjectName("Hint")
        titles.addStretch(1)
        titles.addWidget(name)
        titles.addWidget(version)
        titles.addWidget(purpose)
        titles.addWidget(module)
        titles.addStretch(1)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color: {SKY}; background: {SKY}; max-height: 1px;")
        layout.addWidget(line)

        section = QLabel("Laufzeitumgebung")
        section.setObjectName("SectionTitle")
        layout.addWidget(section)

        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(6)
        for key, value in runtime_environment().items():
            key_label = QLabel(f"{key}:")
            key_label.setStyleSheet(f"color: {TEXT_MUTED};")
            value_label = QLabel(value)
            value_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(key_label, value_label)
        layout.addLayout(form)

        section_repo = QLabel("Quellcode")
        section_repo.setObjectName("SectionTitle")
        layout.addWidget(section_repo)

        repo_row = QHBoxLayout()
        link = QLabel(f'<a href="{REPOSITORY_URL}" style="color:{SKY};">{REPOSITORY_URL}</a>')
        link.setTextFormat(Qt.TextFormat.RichText)
        link.setOpenExternalLinks(False)
        link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        link.setCursor(Qt.CursorShape.PointingHandCursor)
        link.linkActivated.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        repo_row.addWidget(link)
        repo_row.addStretch(1)
        open_button = QPushButton("GitHub-Repository öffnen")
        open_button.setObjectName("PrimaryButton")
        open_button.clicked.connect(self.open_repository)
        repo_row.addWidget(open_button)
        layout.addLayout(repo_row)
        layout.addStretch(1)
        return page

    @staticmethod
    def _build_help_tab() -> QWidget:
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setHtml(HELP_HTML)
        return browser

    @staticmethod
    def _build_reference_tab() -> QWidget:
        table = QTableWidget(len(SCD_REFERENCE_ROWS), len(SCD_REFERENCE_HEADERS))
        table.setHorizontalHeaderLabels(list(SCD_REFERENCE_HEADERS))
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setWordWrap(True)
        table.setAlternatingRowColors(True)
        for row_index, row in enumerate(SCD_REFERENCE_ROWS):
            for column_index, text in enumerate(row):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
                if column_index == 0:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setForeground(QBrush(QColor(SKY)))
                table.setItem(row_index, column_index, item)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column_index in range(1, len(SCD_REFERENCE_HEADERS)):
            header.setSectionResizeMode(column_index, QHeaderView.ResizeMode.Stretch)
        header.sectionResized.connect(lambda *_: table.resizeRowsToContents())
        table.resizeRowsToContents()
        return table
