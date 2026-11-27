"""Hauptfenster von Metis mit Header-Leiste und fünf Arbeitsbereichen (Tabs)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PySide6.QtCore import QDate, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QCloseEvent,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.config import APP_FULL_NAME, APP_NAME, APP_SUBTITLE, APP_VERSION, DB_PATH, EXPORT_DIR
from src.database import (
    ALL_TABLES,
    DATA_TABLES,
    TABLE_AUDIT,
    TABLE_CUSTOMER,
    TABLE_DESCRIPTIONS,
    TABLE_FACT,
    TABLE_PRODUCT,
    TABLE_SCD_TYPES,
    TABLE_STORE,
    ColumnInfo,
    Database,
    TableSnapshot,
    format_value,
    get_full_ddl,
)
from src.etl_engine import (
    STATUS_EXPIRE,
    STATUS_INSERT,
    STATUS_UPDATE,
    Comparison,
    EtlEngine,
    EtlError,
    EtlRunResult,
    RowDiff,
    ValidationCheck,
    loaded_batch_codes,
    make_adhoc_batch,
    validate_warehouse,
)
from src.exporter import ReportExporter, default_filename
from src.testdata import (
    BATCHES,
    ENTITIES,
    ENTITY_HEADERS,
    Batch,
    CustomerRecord,
    ProductRecord,
    SalesRecord,
    StoreRecord,
    get_batch,
    staging_rows,
)
from src.ui import styles
from src.ui.about_dialog import AboutDialog
from src.ui.styles import qt_flags

BATCH_PREREQUISITES: Final[dict[str, str]] = {"T2": "T1", "T3": "T2"}
KNOWN_REGIONS: Final[tuple[str, ...]] = ("Mitte", "Nord", "Nord-Ost", "Ost", "Süd", "Süd-West", "West")


# =============================================================== Hilfsfunktionen
def mono_font(point_size: float = 9.5) -> QFont:
    font = QFont()
    font.setFamilies(list(styles.MONO_FONT_FAMILIES))
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPointSizeF(point_size)
    return font


def ui_font(point_size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(["Segoe UI", "Inter", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Arial"])
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


def configure_table(table: QTableWidget, sortable: bool = False) -> None:
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(26)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setHighlightSections(False)
    table.setSortingEnabled(sortable)
    table.setWordWrap(False)


def legend_chip(text: str, background: str, foreground: str) -> QLabel:
    chip = QLabel(text)
    chip.setObjectName("Legend")
    chip.setStyleSheet(
        f"QLabel#Legend {{ background-color: {background}; color: {foreground}; "
        f"border: 1px solid {foreground}; }}"
    )
    return chip


def section_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label


def hint_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Hint")
    label.setWordWrap(True)
    return label


@dataclass(frozen=True)
class RowStyle:
    background: QColor
    foreground: QColor
    changed_background: QColor
    italic: bool = False


STYLE_INSERT: Final[RowStyle] = RowStyle(
    QColor(styles.STATUS_INSERT_BG), QColor(styles.STATUS_INSERT_FG), QColor("#135C45")
)
STYLE_UPDATE_SCD1: Final[RowStyle] = RowStyle(
    QColor(styles.STATUS_UPDATE_SCD1_BG), QColor(styles.STATUS_UPDATE_SCD1_FG), QColor(styles.CHANGED_CELL_BG_SCD1)
)
STYLE_UPDATE_SCD3: Final[RowStyle] = RowStyle(
    QColor(styles.STATUS_UPDATE_SCD3_BG), QColor(styles.STATUS_UPDATE_SCD3_FG), QColor(styles.CHANGED_CELL_BG_SCD3)
)
STYLE_HISTORIC: Final[RowStyle] = RowStyle(
    QColor(styles.STATUS_HIST_BG), QColor(styles.STATUS_HIST_FG), QColor("#2A3546"), italic=True
)


def row_style(table_name: str | None, diff: RowDiff | None, historic: bool) -> RowStyle | None:
    if diff is not None and diff.status == STATUS_EXPIRE:
        return STYLE_HISTORIC
    if historic:
        return STYLE_HISTORIC
    if diff is None:
        return None
    if diff.status == STATUS_INSERT:
        return STYLE_INSERT
    if table_name == TABLE_STORE:
        return STYLE_UPDATE_SCD3
    return STYLE_UPDATE_SCD1


def status_text(table_name: str | None, diff: RowDiff | None, historic: bool) -> str:
    if diff is not None:
        return {
            STATUS_INSERT: "● INSERT",
            STATUS_UPDATE: "● UPDATE",
            STATUS_EXPIRE: "● HISTORISIERT",
        }[diff.status]
    if table_name == TABLE_PRODUCT:
        return "historisch" if historic else "aktiv"
    return "–"


def fill_table(
    widget: QTableWidget,
    snapshot: TableSnapshot,
    diffs: Mapping[object, RowDiff] | None = None,
    *,
    table_name: str | None = None,
    key_index: int = 0,
    with_status: bool = True,
) -> None:
    """Befüllt ein ``QTableWidget`` mit einem Tabellenstand inkl. Statushervorhebung."""
    diffs = diffs or {}
    columns = list(snapshot.columns)
    headers = (["Status"] if with_status else []) + columns
    offset = 1 if with_status else 0
    current_index = columns.index("is_current") if "is_current" in columns else -1
    sorting = widget.isSortingEnabled()
    widget.setSortingEnabled(False)
    widget.clear()
    widget.setColumnCount(len(headers))
    widget.setRowCount(len(snapshot.rows))
    widget.setHorizontalHeaderLabels(headers)
    for row_index, row in enumerate(snapshot.rows):
        diff = diffs.get(row[key_index])
        historic = table_name == TABLE_PRODUCT and current_index >= 0 and row[current_index] == 0
        style = row_style(table_name, diff, historic)
        values: list[object] = []
        if with_status:
            values.append(status_text(table_name, diff, historic))
        values.extend(row)
        for column_index, value in enumerate(values):
            item = QTableWidgetItem(format_value(value) if column_index >= offset else str(value))
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if value is None:
                item.setForeground(QBrush(QColor(styles.TEXT_DIM)))
            if style is not None:
                item.setBackground(QBrush(style.background))
                item.setForeground(QBrush(style.foreground))
                if style.italic:
                    font = item.font()
                    font.setItalic(True)
                    item.setFont(font)
            column_name = headers[column_index]
            if (
                diff is not None
                and diff.status != STATUS_INSERT
                and column_index >= offset
                and column_name in diff.changed_columns
                and style is not None
                and diff.before is not None
                and diff.after is not None
            ):
                data_index = column_index - offset
                item.setBackground(QBrush(style.changed_background))
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setToolTip(
                    f"{column_name}: {format_value(diff.before[data_index])} → "
                    f"{format_value(diff.after[data_index])}"
                )
            if with_status and column_index == 0 and diff is not None:
                font = item.font()
                font.setBold(True)
                item.setFont(font)
            widget.setItem(row_index, column_index, item)
    widget.resizeColumnsToContents()
    widget.setSortingEnabled(sorting)


# =============================================================== Tab 1 – Datenmodell
class SchemaDiagram(QWidget):
    """Programmatisch gezeichnetes Star Schema mit SCD-Typ-Zuordnung."""

    LOGICAL_WIDTH: Final[float] = 1180.0
    LOGICAL_HEIGHT: Final[float] = 660.0
    BOX_WIDTH: Final[float] = 270.0
    HEADER_HEIGHT: Final[float] = 46.0
    ROW_HEIGHT: Final[float] = 21.0
    POSITIONS: Final[dict[str, tuple[float, float]]] = {
        TABLE_CUSTOMER: (30.0, 40.0),
        TABLE_STORE: (30.0, 380.0),
        TABLE_FACT: (455.0, 200.0),
        TABLE_PRODUCT: (880.0, 30.0),
        TABLE_AUDIT: (880.0, 340.0),
    }
    META_COLUMNS: Final[frozenset[str]] = frozenset(
        {"row_hash", "valid_from", "valid_to", "is_current", "version", "previous_region",
         "region_changed_at", "updated_at"}
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._columns: dict[str, list[ColumnInfo]] = {}
        self.setMinimumSize(720, 400)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_columns(self, columns: dict[str, list[ColumnInfo]]) -> None:
        self._columns = columns
        self.update()

    def _row_y(self, table: str, column: str) -> float:
        _, top = self.POSITIONS[table]
        names = [info.name for info in self._columns.get(table, [])]
        index = names.index(column) if column in names else 0
        return top + self.HEADER_HEIGHT + index * self.ROW_HEIGHT + self.ROW_HEIGHT / 2

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(styles.BG_APP))
        scale = min(self.width() / self.LOGICAL_WIDTH, self.height() / self.LOGICAL_HEIGHT)
        painter.translate(
            (self.width() - self.LOGICAL_WIDTH * scale) / 2,
            (self.height() - self.LOGICAL_HEIGHT * scale) / 2,
        )
        painter.scale(scale, scale)
        self._draw_title(painter)
        if self._columns:
            self._draw_relations(painter)
            for table in ALL_TABLES:
                self._draw_box(painter, table)
        painter.end()

    def _draw_title(self, painter: QPainter) -> None:
        painter.setPen(QColor(styles.SKY))
        painter.setFont(ui_font(15, QFont.Weight.Bold))
        painter.drawText(
            QRectF(330, 26, 520, 28),
            qt_flags(Qt.AlignmentFlag.AlignCenter),
            "Star Schema – Metis Data Warehouse",
        )
        painter.setPen(QColor(styles.TEXT_MUTED))
        painter.setFont(ui_font(9))
        lines = (
            "PK = Surrogate Key · FK = Fremdschlüssel · BK = Business Key",
            "● = SCD-überwachtes Attribut · kursiv = SCD-Metadaten",
            "Fakten binden je Auftrag genau eine Dimensionsversion (n : 1)",
        )
        for index, line in enumerate(lines):
            painter.drawText(QRectF(330, 62 + index * 20, 520, 20), qt_flags(Qt.AlignmentFlag.AlignCenter), line)
        chips = (("SCD 1", "Überschreiben"), ("SCD 2", "Versionen"), ("SCD 3", "Vorwert"), ("FAKT", "Kennzahlen"))
        x = 370.0
        for label, caption in chips:
            color = QColor(styles.SCD_COLORS[label])
            rect = QRectF(x, 136, 104, 22)
            path = QPainterPath()
            path.addRoundedRect(rect, 11, 11)
            fill = QColor(color)
            fill.setAlpha(45)
            painter.fillPath(path, QBrush(fill))
            painter.setPen(QPen(color, 1.2))
            painter.drawPath(path)
            painter.setFont(ui_font(8.5, QFont.Weight.Bold))
            painter.drawText(rect, qt_flags(Qt.AlignmentFlag.AlignCenter), f"{label} · {caption}")
            x += 112

    def _draw_relations(self, painter: QPainter) -> None:
        fact_left, _ = self.POSITIONS[TABLE_FACT]
        fact_right = fact_left + self.BOX_WIDTH
        for info in self._columns.get(TABLE_FACT, []):
            if not info.references:
                continue
            target_table, target_column = info.references.split(".", 1)
            if target_table not in self.POSITIONS:
                continue
            target_left, _ = self.POSITIONS[target_table]
            start_y = self._row_y(TABLE_FACT, info.name)
            end_y = self._row_y(target_table, target_column)
            if target_left < fact_left:
                start = QPointF(fact_left, start_y)
                end = QPointF(target_left + self.BOX_WIDTH, end_y)
            else:
                start = QPointF(fact_right, start_y)
                end = QPointF(target_left, end_y)
            color = QColor(styles.SCD_COLORS[TABLE_SCD_TYPES[target_table]])
            path = QPainterPath(start)
            middle_x = (start.x() + end.x()) / 2
            path.cubicTo(QPointF(middle_x, start.y()), QPointF(middle_x, end.y()), end)
            painter.setPen(QPen(color, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.setBrush(QBrush(color))
            painter.drawEllipse(start, 4, 4)
            painter.drawEllipse(end, 4, 4)
            painter.setFont(ui_font(8.5, QFont.Weight.Bold))
            direction = 1 if end.x() > start.x() else -1
            painter.drawText(
                QRectF(start.x() + (6 if direction > 0 else -26), start.y() - 18, 20, 14),
                qt_flags(Qt.AlignmentFlag.AlignCenter),
                "n",
            )
            painter.drawText(
                QRectF(end.x() - (26 if direction > 0 else -6), end.y() - 18, 20, 14),
                qt_flags(Qt.AlignmentFlag.AlignCenter),
                "1",
            )

    def _draw_box(self, painter: QPainter, table: str) -> None:
        columns = self._columns.get(table, [])
        left, top = self.POSITIONS[table]
        height = self.HEADER_HEIGHT + len(columns) * self.ROW_HEIGHT + 8
        color = QColor(styles.SCD_COLORS[TABLE_SCD_TYPES[table]])
        box = QRectF(left, top, self.BOX_WIDTH, height)

        outline = QPainterPath()
        outline.addRoundedRect(box, 8, 8)
        painter.fillPath(outline, QBrush(QColor(styles.BG_PANEL)))
        header = QRectF(left, top, self.BOX_WIDTH, self.HEADER_HEIGHT)
        header_path = QPainterPath()
        header_path.addRoundedRect(header, 8, 8)
        header_fill = QColor(color)
        header_fill.setAlpha(60)
        painter.fillPath(header_path, QBrush(header_fill))
        pen = QPen(color, 1.6)
        if table == TABLE_AUDIT:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)

        painter.setPen(QColor(styles.TEXT))
        painter.setFont(mono_font(10.5))
        painter.drawText(
            QRectF(left + 12, top + 4, self.BOX_WIDTH - 90, 22),
            qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
            table,
        )
        badge = QRectF(left + self.BOX_WIDTH - 70, top + 7, 60, 18)
        badge_path = QPainterPath()
        badge_path.addRoundedRect(badge, 9, 9)
        painter.fillPath(badge_path, QBrush(color))
        painter.setPen(QColor(styles.BG_APP))
        painter.setFont(ui_font(8, QFont.Weight.Black))
        painter.drawText(badge, qt_flags(Qt.AlignmentFlag.AlignCenter), TABLE_SCD_TYPES[table])
        painter.setPen(QColor(styles.TEXT_MUTED))
        painter.setFont(ui_font(8))
        painter.drawText(
            QRectF(left + 12, top + 25, self.BOX_WIDTH - 20, 16),
            qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
            TABLE_DESCRIPTIONS[table],
        )

        for index, info in enumerate(columns):
            y = top + self.HEADER_HEIGHT + index * self.ROW_HEIGHT
            if index % 2 == 1:
                painter.fillRect(QRectF(left + 1, y, self.BOX_WIDTH - 2, self.ROW_HEIGHT), QColor(34, 47, 68))
            marker = info.marker
            marker_color = {
                "PK": QColor(styles.AMBER),
                "FK": QColor(styles.EMERALD),
                "BK": QColor(styles.SKY),
            }.get(marker, QColor(styles.TEXT_DIM))
            painter.setPen(marker_color)
            painter.setFont(ui_font(7.5, QFont.Weight.Black))
            painter.drawText(
                QRectF(left + 8, y, 26, self.ROW_HEIGHT),
                qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
                marker,
            )
            name_font = mono_font(9)
            if info.name in self.META_COLUMNS:
                name_font.setItalic(True)
                painter.setPen(QColor(styles.TEXT_MUTED))
            elif info.tracked:
                name_font.setBold(True)
                painter.setPen(color)
            else:
                painter.setPen(QColor(styles.TEXT))
            painter.setFont(name_font)
            label = f"● {info.name}" if info.tracked else info.name
            painter.drawText(
                QRectF(left + 36, y, 150, self.ROW_HEIGHT),
                qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
                label,
            )
            painter.setPen(QColor(styles.TEXT_DIM))
            painter.setFont(mono_font(8))
            type_text = info.data_type + (" NN" if info.not_null else "")
            painter.drawText(
                QRectF(left + 150, y, self.BOX_WIDTH - 160, self.ROW_HEIGHT),
                qt_flags(Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignVCenter),
                type_text,
            )


class DataModelTab(QWidget):
    """Tab 1: Visuelle Übersicht des Star Schemas und kopierbare DDL."""

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = database
        self.diagram = SchemaDiagram()
        self.ddl_view = QPlainTextEdit()
        self.ddl_view.setReadOnly(True)
        self.ddl_view.setFont(mono_font(10))
        self.ddl_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        copy_button = QPushButton("DDL in Zwischenablage kopieren")
        copy_button.setObjectName("PrimaryButton")
        copy_button.clicked.connect(self.copy_ddl)
        self.copy_feedback = hint_label("")

        ddl_box = QGroupBox("SQL-DDL (CREATE TABLE-Statements)")
        ddl_layout = QVBoxLayout(ddl_box)
        toolbar = QHBoxLayout()
        toolbar.addWidget(hint_label("Vollständiges, direkt in SQLite ausführbares Schema-Skript."))
        toolbar.addStretch(1)
        toolbar.addWidget(self.copy_feedback)
        toolbar.addWidget(copy_button)
        ddl_layout.addLayout(toolbar)
        ddl_layout.addWidget(self.ddl_view)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.diagram)
        splitter.addWidget(ddl_box)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(splitter)
        self.refresh()

    def refresh(self) -> None:
        self.diagram.set_columns({table: self.db.table_columns(table) for table in ALL_TABLES})
        self.ddl_view.setPlainText(get_full_ddl())

    def copy_ddl(self) -> None:
        clipboard = QGuiApplication.clipboard()
        clipboard.setText(self.ddl_view.toPlainText())
        self.copy_feedback.setText("✓ kopiert")


# =============================================================== Tab 2 – Staging
class StagingTab(QWidget):
    """Tab 2: Quelldaten der Batches T1–T3 (filterbar) und Formular für Ad-hoc-Änderungen."""

    adhoc_requested = Signal(object)

    ENTITY_CUSTOMER_FORM: Final[str] = "Kunde – SCD 1 (Überschreiben)"
    ENTITY_PRODUCT_FORM: Final[str] = "Produkt – SCD 2 (neue Version)"
    ENTITY_STORE_FORM: Final[str] = "Standort – SCD 3 (Regionswechsel)"
    ENTITY_SALES_FORM: Final[str] = "Verkauf – Fakt (SK-Lookup)"

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = database
        self._customers: dict[str, tuple[str, str, str]] = {}
        self._products: dict[str, tuple[str, str, float]] = {}
        self._stores: dict[str, tuple[str, str]] = {}

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_staging_panel())
        splitter.addWidget(self._build_adhoc_panel())
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([900, 380])

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(splitter)
        self.refresh_staging()
        self.refresh_lookups()

    # ------------------------------------------------------------ Staging-Ansicht
    def _build_staging_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.addWidget(section_title("Staging-Bereich – Quelldaten der Lade-Batches"))

        filters = QHBoxLayout()
        self.batch_filter = QComboBox()
        self.batch_filter.addItem("Alle Batches", "")
        for batch in BATCHES:
            self.batch_filter.addItem(f"{batch.code} – {batch.batch_date} ({batch.title})", batch.code)
        self.entity_filter = QComboBox()
        self.entity_filter.addItems(list(ENTITIES))
        self.text_filter = QLineEdit()
        self.text_filter.setPlaceholderText("Volltextfilter (z. B. PROD-2002, SCD 2, Süd)…")
        self.text_filter.setClearButtonEnabled(True)
        filters.addWidget(QLabel("Batch:"))
        filters.addWidget(self.batch_filter)
        filters.addWidget(QLabel("Entität:"))
        filters.addWidget(self.entity_filter)
        filters.addWidget(self.text_filter, 1)
        layout.addLayout(filters)

        self.batch_info = hint_label("")
        layout.addWidget(self.batch_info)

        self.staging_table = QTableWidget()
        configure_table(self.staging_table, sortable=True)
        layout.addWidget(self.staging_table, 1)
        self.row_counter = hint_label("")
        layout.addWidget(self.row_counter)

        self.batch_filter.currentIndexChanged.connect(self.refresh_staging)
        self.entity_filter.currentIndexChanged.connect(self.refresh_staging)
        self.text_filter.textChanged.connect(self.refresh_staging)
        return panel

    def refresh_staging(self) -> None:
        code = str(self.batch_filter.currentData() or "")
        entity = self.entity_filter.currentText()
        needle = self.text_filter.text().strip().lower()
        batches = [get_batch(code)] if code else list(BATCHES)
        headers = ["batch", "stichtag", *ENTITY_HEADERS[entity], "hinweis"]
        rows: list[tuple[str, ...]] = []
        for batch in batches:
            for values in staging_rows(batch, entity):
                row = (batch.code, batch.batch_date, *values)
                if needle and not any(needle in value.lower() for value in row):
                    continue
                rows.append(row)
        self.batch_info.setText(
            " ".join(f"<b>{batch.code}</b> ({batch.batch_date}): {batch.description}" for batch in batches)
            if code
            else "Drei aufeinander aufbauende Ladezyklen: T1 Initial Load → T2 erste Änderungen → "
            "T3 zweite Änderungsrunde mit SCD-3-Grenzfall und Late Arriving Fact."
        )
        self.staging_table.setSortingEnabled(False)
        self.staging_table.clear()
        self.staging_table.setColumnCount(len(headers))
        self.staging_table.setRowCount(len(rows))
        self.staging_table.setHorizontalHeaderLabels(headers)
        batch_colors = {"T1": styles.EMERALD, "T2": styles.AMBER, "T3": styles.VIOLET}
        for row_index, row in enumerate(rows):
            for column_index, value in enumerate(row):
                item = QTableWidgetItem(value)
                if column_index == 0:
                    item.setForeground(QBrush(QColor(batch_colors.get(value, styles.TEXT))))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                elif column_index == len(row) - 1 and value.startswith("SCD"):
                    item.setForeground(QBrush(QColor(styles.SKY)))
                elif column_index == len(row) - 1:
                    item.setForeground(QBrush(QColor(styles.TEXT_MUTED)))
                self.staging_table.setItem(row_index, column_index, item)
        self.staging_table.resizeColumnsToContents()
        self.staging_table.setSortingEnabled(True)
        self.row_counter.setText(f"{len(rows)} Staging-Datensätze angezeigt.")

    # ------------------------------------------------------------ Ad-hoc-Formular
    def _build_adhoc_panel(self) -> QWidget:
        box = QGroupBox("Ad-hoc-Änderung einspeisen")
        box.setMinimumWidth(340)
        layout = QVBoxLayout(box)
        layout.addWidget(
            hint_label(
                "Eigene Szenarien live testen: Ein bestehender Business Key wird gemäß der SCD-Regel "
                "geändert, ein neuer Business Key wird neu angelegt. Die Änderung läuft als eigener "
                "ETL-Lauf (AD-HOC) inklusive Audit-Log."
            )
        )
        self.entity_select = QComboBox()
        self.entity_select.addItems(
            [self.ENTITY_CUSTOMER_FORM, self.ENTITY_PRODUCT_FORM, self.ENTITY_STORE_FORM, self.ENTITY_SALES_FORM]
        )
        self.batch_date = QDateEdit(QDate.currentDate())
        self.batch_date.setCalendarPopup(True)
        self.batch_date.setDisplayFormat("yyyy-MM-dd")
        common = QFormLayout()
        common.addRow("Entität:", self.entity_select)
        common.addRow("Stichtag:", self.batch_date)
        layout.addLayout(common)

        self.form_stack = QStackedWidget()
        self.form_stack.addWidget(self._build_customer_form())
        self.form_stack.addWidget(self._build_product_form())
        self.form_stack.addWidget(self._build_store_form())
        self.form_stack.addWidget(self._build_sales_form())
        layout.addWidget(self.form_stack)
        self.entity_select.currentIndexChanged.connect(self.form_stack.setCurrentIndex)

        apply_button = QPushButton("Änderung als Ad-hoc-Batch laden")
        apply_button.setObjectName("SuccessButton")
        apply_button.clicked.connect(self._emit_adhoc)
        layout.addWidget(apply_button)
        self.form_feedback = hint_label("")
        layout.addWidget(self.form_feedback)
        layout.addStretch(1)
        return box

    @staticmethod
    def _key_combo() -> QComboBox:
        combo = QComboBox()
        combo.setEditable(True)
        combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        return combo

    def _build_customer_form(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 6, 0, 6)
        self.customer_bk = self._key_combo()
        self.customer_name = QLineEdit()
        self.customer_email = QLineEdit()
        self.customer_city = QLineEdit()
        form.addRow("customer_bk:", self.customer_bk)
        form.addRow("customer_name:", self.customer_name)
        form.addRow("email:", self.customer_email)
        form.addRow("city:", self.customer_city)
        self.customer_bk.currentTextChanged.connect(self._prefill_customer)
        return page

    def _build_product_form(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 6, 0, 6)
        self.product_bk = self._key_combo()
        self.product_name = QLineEdit()
        self.product_category = QComboBox()
        self.product_category.setEditable(True)
        self.product_price = QDoubleSpinBox()
        self.product_price.setDecimals(2)
        self.product_price.setRange(0.0, 1_000_000.0)
        self.product_price.setSingleStep(10.0)
        self.product_price.setSuffix(" €")
        form.addRow("product_bk:", self.product_bk)
        form.addRow("product_name:", self.product_name)
        form.addRow("category ●:", self.product_category)
        form.addRow("unit_price ●:", self.product_price)
        form.addRow(hint_label("● überwacht: Änderung erzeugt eine neue Version."))
        self.product_bk.currentTextChanged.connect(self._prefill_product)
        return page

    def _build_store_form(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 6, 0, 6)
        self.store_bk = self._key_combo()
        self.store_name = QLineEdit()
        self.store_region = QComboBox()
        self.store_region.setEditable(True)
        self.store_region.addItems(list(KNOWN_REGIONS))
        form.addRow("store_bk:", self.store_bk)
        form.addRow("store_name:", self.store_name)
        form.addRow("region ●:", self.store_region)
        form.addRow(hint_label("● Regionswechsel verschiebt current_region nach previous_region."))
        self.store_bk.currentTextChanged.connect(self._prefill_store)
        return page

    def _build_sales_form(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 6, 0, 6)
        self.sales_order_id = QLineEdit()
        self.sales_order_date = QDateEdit(QDate.currentDate())
        self.sales_order_date.setCalendarPopup(True)
        self.sales_order_date.setDisplayFormat("yyyy-MM-dd")
        self.sales_customer = QComboBox()
        self.sales_product = QComboBox()
        self.sales_store = QComboBox()
        self.sales_quantity = QSpinBox()
        self.sales_quantity.setRange(1, 100_000)
        form.addRow("order_id:", self.sales_order_id)
        form.addRow("order_date:", self.sales_order_date)
        form.addRow("customer_bk:", self.sales_customer)
        form.addRow("product_bk:", self.sales_product)
        form.addRow("store_bk:", self.sales_store)
        form.addRow("quantity:", self.sales_quantity)
        form.addRow(hint_label("Der Verkauf wird an die am order_date gültige Produktversion gebunden."))
        return page

    @staticmethod
    def _reload_combo(combo: QComboBox, values: Sequence[str]) -> None:
        current = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(list(values))
        if current:
            index = combo.findText(current)
            if index >= 0:
                combo.setCurrentIndex(index)
            elif combo.isEditable():
                combo.setEditText(current)
        combo.blockSignals(False)

    def refresh_lookups(self) -> None:
        self._customers = self.db.customer_lookup()
        self._products = self.db.product_lookup()
        self._stores = self.db.store_lookup()
        self._reload_combo(self.customer_bk, list(self._customers))
        self._reload_combo(self.product_bk, list(self._products))
        self._reload_combo(self.store_bk, list(self._stores))
        self._reload_combo(self.sales_customer, list(self._customers))
        self._reload_combo(self.sales_product, list(self._products))
        self._reload_combo(self.sales_store, list(self._stores))
        categories = sorted(set(self.db.product_categories()) | {"Hardware", "Lagertechnik", "Verpackung"})
        self._reload_combo(self.product_category, categories)
        self.sales_order_id.setText(self.db.next_adhoc_order_id())
        self._prefill_customer(self.customer_bk.currentText())
        self._prefill_product(self.product_bk.currentText())
        self._prefill_store(self.store_bk.currentText())

    def _prefill_customer(self, key: str) -> None:
        values = self._customers.get(key.strip())
        if values is not None:
            name, email, city = values
            self.customer_name.setText(name)
            self.customer_email.setText(email)
            self.customer_city.setText(city)

    def _prefill_product(self, key: str) -> None:
        values = self._products.get(key.strip())
        if values is not None:
            name, category, price = values
            self.product_name.setText(name)
            self.product_category.setEditText(category)
            self.product_price.setValue(price)

    def _prefill_store(self, key: str) -> None:
        values = self._stores.get(key.strip())
        if values is not None:
            name, region = values
            self.store_name.setText(name)
            self.store_region.setEditText(region)

    def build_adhoc_batch(self) -> Batch:
        """Erzeugt aus dem Formular einen Ad-hoc-Batch (wirft ``ValueError`` bei fehlenden Eingaben)."""
        batch_date = self.batch_date.date().toString("yyyy-MM-dd")
        index = self.entity_select.currentIndex()
        if index == 0:
            record = CustomerRecord(
                self.customer_bk.currentText().strip(),
                self.customer_name.text().strip(),
                self.customer_email.text().strip(),
                self.customer_city.text().strip(),
            )
            if not all((record.customer_bk, record.customer_name, record.email, record.city)):
                raise ValueError("Bitte alle Kundenfelder ausfüllen.")
            return make_adhoc_batch(batch_date, f"Kunde {record.customer_bk}", customers=(record,))
        if index == 1:
            product = ProductRecord(
                self.product_bk.currentText().strip(),
                self.product_name.text().strip(),
                self.product_category.currentText().strip(),
                round(self.product_price.value(), 2),
            )
            if not all((product.product_bk, product.product_name, product.category)):
                raise ValueError("Bitte alle Produktfelder ausfüllen.")
            return make_adhoc_batch(batch_date, f"Produkt {product.product_bk}", products=(product,))
        if index == 2:
            store = StoreRecord(
                self.store_bk.currentText().strip(),
                self.store_name.text().strip(),
                self.store_region.currentText().strip(),
            )
            if not all((store.store_bk, store.store_name, store.region)):
                raise ValueError("Bitte alle Standortfelder ausfüllen.")
            return make_adhoc_batch(batch_date, f"Standort {store.store_bk}", stores=(store,))
        sale = SalesRecord(
            self.sales_order_id.text().strip(),
            self.sales_order_date.date().toString("yyyy-MM-dd"),
            self.sales_customer.currentText().strip(),
            self.sales_product.currentText().strip(),
            self.sales_store.currentText().strip(),
            self.sales_quantity.value(),
        )
        if not all((sale.order_id, sale.customer_bk, sale.product_bk, sale.store_bk)):
            raise ValueError("Für Verkäufe müssen Kunden, Produkte und Standorte geladen sein.")
        return make_adhoc_batch(batch_date, f"Verkauf {sale.order_id}", sales=(sale,))

    def _emit_adhoc(self) -> None:
        try:
            batch = self.build_adhoc_batch()
        except (ValueError, EtlError) as exc:
            self.form_feedback.setText(f"⚠ {exc}")
            return
        self.form_feedback.setText("")
        self.adhoc_requested.emit(batch)

    def show_feedback(self, text: str) -> None:
        self.form_feedback.setText(text)


# =============================================================== Tab 3 – Zieltabellen
class WarehouseTab(QWidget):
    """Tab 3: Live-Sicht auf Zieldimensionen und Fakten mit Statushervorhebung."""

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = database
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        top = QHBoxLayout()
        top.addWidget(section_title("Zieldimensionen & Fakten"))
        top.addSpacing(12)
        top.addWidget(legend_chip("● INSERT – neu eingefügt", styles.STATUS_INSERT_BG, styles.STATUS_INSERT_FG))
        top.addWidget(legend_chip("● UPDATE – SCD 1", styles.STATUS_UPDATE_SCD1_BG, styles.STATUS_UPDATE_SCD1_FG))
        top.addWidget(legend_chip("● UPDATE – SCD 3", styles.STATUS_UPDATE_SCD3_BG, styles.STATUS_UPDATE_SCD3_FG))
        top.addWidget(legend_chip("historisiert (is_current = 0)", styles.STATUS_HIST_BG, styles.TEXT_MUTED))
        top.addStretch(1)
        layout.addLayout(top)
        self.run_label = hint_label("Noch kein ETL-Lauf in dieser Sitzung.")
        layout.addWidget(self.run_label)

        self.sub_tabs = QTabWidget()
        self.tables: dict[str, QTableWidget] = {}
        for table in DATA_TABLES:
            widget = QTableWidget()
            configure_table(widget)
            self.tables[table] = widget
            self.sub_tabs.addTab(widget, f"{table}  ·  {TABLE_SCD_TYPES[table]}")
        self.resolved_table = QTableWidget()
        configure_table(self.resolved_table)
        self.sub_tabs.addTab(self.resolved_table, "fact_sales ⋈ Dimensionen")
        layout.addWidget(self.sub_tabs, 1)
        self.caption = hint_label("")
        layout.addWidget(self.caption)
        self.sub_tabs.currentChanged.connect(self._update_caption)

    def refresh(self, comparison: Comparison | None) -> None:
        for table, widget in self.tables.items():
            diffs = comparison.status_map(table) if comparison else {}
            fill_table(widget, self.db.fetch_table(table), diffs, table_name=table)
        fact_diffs = comparison.status_map(TABLE_FACT) if comparison else {}
        by_order: dict[object, RowDiff] = {diff.business_key: diff for diff in fact_diffs.values()}
        fill_table(self.resolved_table, self.db.fact_sales_resolved(), by_order, table_name=TABLE_FACT)
        if comparison is not None:
            counts = comparison.counts()
            self.run_label.setText(
                f"Hervorhebung bezieht sich auf: <b>{comparison.label}</b> – "
                f"{counts[STATUS_INSERT]} INSERT, {counts[STATUS_UPDATE]} UPDATE, "
                f"{counts[STATUS_EXPIRE]} historisiert."
            )
        else:
            self.run_label.setText("Noch kein ETL-Lauf in dieser Sitzung – historisierte SCD-2-Versionen sind grau.")
        self._update_caption()

    def _update_caption(self) -> None:
        index = self.sub_tabs.currentIndex()
        if index < len(DATA_TABLES):
            table = DATA_TABLES[index]
            self.caption.setText(f"{table}: {TABLE_DESCRIPTIONS[table]} – {self.db.row_count(table)} Zeilen.")
        else:
            self.caption.setText(
                "Join der Faktentabelle mit allen Dimensionen: product_version, valid_from und valid_to "
                "belegen die zeitpunktgenaue Bindung jedes Verkaufs an die damals gültige Produktversion."
            )


# =============================================================== Tab 4 – Vergleich & Log
class ComparisonTab(QWidget):
    """Tab 4: Vorher-/Nachher-Vergleich, Änderungsdetails, Audit-Log und Validierung."""

    def __init__(self, database: Database, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = database
        self._comparison: Comparison | None = None
        self._highlight_runs: set[int] = set()
        self._warnings: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        top = QHBoxLayout()
        top.addWidget(section_title("Vorher-/Nachher-Vergleich"))
        top.addSpacing(12)
        top.addWidget(QLabel("Tabelle:"))
        self.table_select = QComboBox()
        self.table_select.addItems(list(DATA_TABLES))
        top.addWidget(self.table_select)
        self.counts_label = QLabel("")
        top.addSpacing(12)
        top.addWidget(self.counts_label)
        top.addStretch(1)
        layout.addLayout(top)
        self.run_label = hint_label("Noch kein ETL-Lauf in dieser Sitzung.")
        layout.addWidget(self.run_label)

        self.before_table = QTableWidget()
        self.after_table = QTableWidget()
        configure_table(self.before_table)
        configure_table(self.after_table)
        before_box = QGroupBox("VORHER – Stand vor dem letzten ETL-Lauf")
        QVBoxLayout(before_box).addWidget(self.before_table)
        after_box = QGroupBox("NACHHER – Stand nach dem letzten ETL-Lauf")
        QVBoxLayout(after_box).addWidget(self.after_table)
        compare_split = QSplitter(Qt.Orientation.Horizontal)
        compare_split.addWidget(before_box)
        compare_split.addWidget(after_box)

        self.detail_tabs = QTabWidget()
        self.changes_table = QTableWidget()
        self.audit_table = QTableWidget()
        self.validation_table = QTableWidget()
        for widget in (self.changes_table, self.audit_table, self.validation_table):
            configure_table(widget)
        self.warnings_view = QPlainTextEdit()
        self.warnings_view.setReadOnly(True)
        self.warnings_view.setFont(mono_font(9.5))
        self.detail_tabs.addTab(self.changes_table, "Änderungsdetails")
        self.detail_tabs.addTab(self.audit_table, "ETL-Audit-Log (etl_audit_log)")
        self.detail_tabs.addTab(self.validation_table, "Fachliche Validierung")
        self.detail_tabs.addTab(self.warnings_view, "Warnungen")

        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.addWidget(compare_split)
        vertical.addWidget(self.detail_tabs)
        vertical.setStretchFactor(0, 3)
        vertical.setStretchFactor(1, 2)
        layout.addWidget(vertical, 1)
        self.table_select.currentIndexChanged.connect(self._refresh_comparison_tables)

    def set_comparison(self, comparison: Comparison | None, run_ids: set[int], warnings: list[str]) -> None:
        self._comparison = comparison
        self._highlight_runs = run_ids
        self._warnings = warnings
        self.refresh()

    def refresh(self) -> None:
        self._refresh_comparison_tables()
        self._refresh_changes()
        self._refresh_audit()
        self._refresh_validation()
        self.warnings_view.setPlainText(
            "\n".join(self._warnings) if self._warnings else "Keine Warnungen im letzten ETL-Lauf."
        )
        self.detail_tabs.setTabText(3, f"Warnungen ({len(self._warnings)})")

    def _refresh_comparison_tables(self) -> None:
        table = self.table_select.currentText()
        if self._comparison is None:
            current = self.db.fetch_table(table)
            empty = TableSnapshot(table, current.columns, ())
            fill_table(self.before_table, empty, table_name=table)
            fill_table(self.after_table, current, table_name=table)
            self.counts_label.setText("")
            return
        diffs = self._comparison.status_map(table)
        before = self._comparison.before[table]
        after = self._comparison.after[table]
        fill_table(self.before_table, before, diffs, table_name=table)
        fill_table(self.after_table, after, diffs, table_name=table)
        inserted = sum(1 for diff in diffs.values() if diff.status == STATUS_INSERT)
        updated = sum(1 for diff in diffs.values() if diff.status == STATUS_UPDATE)
        expired = sum(1 for diff in diffs.values() if diff.status == STATUS_EXPIRE)
        self.counts_label.setText(
            f"<span style='color:{styles.STATUS_INSERT_FG}'>+{inserted} INSERT</span> · "
            f"<span style='color:{styles.STATUS_UPDATE_SCD1_FG}'>{updated} UPDATE</span> · "
            f"<span style='color:{styles.TEXT_MUTED}'>{expired} historisiert</span> · "
            f"Zeilen {len(before.rows)} → {len(after.rows)}"
        )
        self.run_label.setText(f"Vergleich für: <b>{self._comparison.label}</b>")

    def _refresh_changes(self) -> None:
        headers = ("Tabelle", "Surrogate Key", "Business Key", "Aktion", "Details")
        diffs = self._comparison.all_diffs() if self._comparison else []
        self.changes_table.clear()
        self.changes_table.setColumnCount(len(headers))
        self.changes_table.setHorizontalHeaderLabels(list(headers))
        self.changes_table.setRowCount(len(diffs))
        for row_index, diff in enumerate(diffs):
            columns = self._comparison.after[diff.table_name].columns if self._comparison else ()
            style = row_style(diff.table_name, diff, False)
            values = (diff.table_name, format_value(diff.key), diff.business_key, diff.status, diff.describe(columns))
            for column_index, value in enumerate(values):
                item = QTableWidgetItem(value)
                if style is not None:
                    item.setBackground(QBrush(style.background))
                    item.setForeground(QBrush(style.foreground))
                self.changes_table.setItem(row_index, column_index, item)
        self.changes_table.resizeColumnsToContents()

    def _refresh_audit(self) -> None:
        snapshot = self.db.fetch_table(TABLE_AUDIT, newest_first=True)
        fill_table(self.audit_table, snapshot, with_status=False)
        run_index = snapshot.column_index("run_id")
        for row_index, row in enumerate(snapshot.rows):
            if row[run_index] in self._highlight_runs:
                for column_index in range(self.audit_table.columnCount()):
                    item = self.audit_table.item(row_index, column_index)
                    if item is not None:
                        item.setBackground(QBrush(STYLE_INSERT.background))
                        item.setForeground(QBrush(STYLE_INSERT.foreground))

    def _refresh_validation(self) -> None:
        checks: list[ValidationCheck] = validate_warehouse(self.db)
        headers = ("Prüfung", "Ergebnis", "Detail")
        self.validation_table.clear()
        self.validation_table.setColumnCount(len(headers))
        self.validation_table.setHorizontalHeaderLabels(list(headers))
        self.validation_table.setRowCount(len(checks))
        for row_index, check in enumerate(checks):
            color = QColor(styles.EMERALD if check.passed else styles.ROSE)
            for column_index, value in enumerate(
                (check.name, "✓ bestanden" if check.passed else "✗ verletzt", check.detail)
            ):
                item = QTableWidgetItem(value)
                if column_index == 1:
                    item.setForeground(QBrush(color))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.validation_table.setItem(row_index, column_index, item)
        self.validation_table.resizeColumnsToContents()
        failed = sum(1 for check in checks if not check.passed)
        self.detail_tabs.setTabText(2, "Fachliche Validierung" + (f" ({failed} ✗)" if failed else " (✓)"))


# =============================================================== Tab 5 – Export
class ReportTab(QWidget):
    """Tab 5: Live-Vorschau des Markdown-Berichts und Export-Buttons."""

    export_requested = Signal(str)

    def __init__(self, exporter: ReportExporter, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.exporter = exporter
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)

        top = QHBoxLayout()
        top.addWidget(section_title("Berichts-Vorschau (Markdown)"))
        top.addSpacing(16)
        self.rendered_radio = QRadioButton("Gerendert")
        self.source_radio = QRadioButton("Markdown-Quelltext")
        self.rendered_radio.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.rendered_radio)
        group.addButton(self.source_radio)
        top.addWidget(self.rendered_radio)
        top.addWidget(self.source_radio)
        top.addStretch(1)
        refresh_button = QPushButton("Vorschau aktualisieren")
        refresh_button.clicked.connect(self.refresh)
        top.addWidget(refresh_button)
        layout.addLayout(top)

        self.preview_stack = QStackedWidget()
        self.rendered_view = QTextBrowser()
        self.rendered_view.setOpenExternalLinks(True)
        self.source_view = QPlainTextEdit()
        self.source_view.setReadOnly(True)
        self.source_view.setFont(mono_font(9.5))
        self.source_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview_stack.addWidget(self.rendered_view)
        self.preview_stack.addWidget(self.source_view)
        layout.addWidget(self.preview_stack, 1)
        self.rendered_radio.toggled.connect(
            lambda checked: self.preview_stack.setCurrentIndex(0 if checked else 1)
        )

        export_box = QGroupBox("Export")
        export_layout = QHBoxLayout(export_box)
        buttons = (
            ("Markdown (.md)", "md", "PrimaryButton"),
            ("HTML-Report (.html)", "html", ""),
            ("CSV-Paket (Ordner)", "csv", ""),
            ("SQL-Dump (.sql)", "sql", ""),
            ("Komplettpaket (alle Formate)", "all", "SuccessButton"),
        )
        for text, kind, object_name in buttons:
            button = QPushButton(text)
            if object_name:
                button.setObjectName(object_name)
            button.clicked.connect(lambda _checked=False, k=kind: self.export_requested.emit(k))
            export_layout.addWidget(button)
        export_layout.addStretch(1)
        export_layout.addWidget(hint_label(f"Standardordner: {EXPORT_DIR}"))
        layout.addWidget(export_box)

    def refresh(self) -> None:
        markdown = self.exporter.build_markdown()
        scroll_rendered = self.rendered_view.verticalScrollBar().value()
        scroll_source = self.source_view.verticalScrollBar().value()
        self.rendered_view.setMarkdown(markdown)
        self.source_view.setPlainText(markdown)
        self.rendered_view.verticalScrollBar().setValue(scroll_rendered)
        self.source_view.verticalScrollBar().setValue(scroll_source)


# =============================================================== Hauptfenster
class MainWindow(QMainWindow):
    """Hauptfenster von Metis."""

    def __init__(self, db_path: Path = DB_PATH, export_dir: Path = EXPORT_DIR) -> None:
        super().__init__()
        self.db = Database(db_path)
        self.engine = EtlEngine(self.db)
        self.exporter = ReportExporter(self.db)
        self.export_dir = export_dir
        self.last_comparison: Comparison | None = None
        self.last_results: list[EtlRunResult] = []

        self.setWindowTitle(f"{APP_FULL_NAME} v{APP_VERSION}")
        self.resize(1440, 900)
        self.setMinimumSize(1180, 720)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(False)
        self.model_tab = DataModelTab(self.db)
        self.staging_tab = StagingTab(self.db)
        self.warehouse_tab = WarehouseTab(self.db)
        self.comparison_tab = ComparisonTab(self.db)
        self.report_tab = ReportTab(self.exporter)
        self.tabs.addTab(self.model_tab, "1 · Datenmodell & DDL")
        self.tabs.addTab(self.staging_tab, "2 · Staging & Testdaten")
        self.tabs.addTab(self.warehouse_tab, "3 · Zieldimensionen & Fakten")
        self.tabs.addTab(self.comparison_tab, "4 · Vorher/Nachher & ETL-Log")
        self.tabs.addTab(self.report_tab, "5 · Export & Bericht")
        tab_container = QWidget()
        tab_layout = QVBoxLayout(tab_container)
        tab_layout.setContentsMargins(10, 10, 10, 6)
        tab_layout.addWidget(self.tabs)
        root.addWidget(tab_container, 1)
        self.setCentralWidget(central)

        self.stats_label = QLabel("")
        self.statusBar().addPermanentWidget(self.stats_label)

        self.staging_tab.adhoc_requested.connect(self.run_adhoc_batch)
        self.report_tab.export_requested.connect(self.export)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.refresh_views()
        if self.db.is_empty():
            self.statusBar().showMessage(
                f"Datenbank {self.db.path.name} initialisiert (leeres Star Schema) – starten Sie mit „Batch T1 laden“."
            )
        else:
            self.statusBar().showMessage(f"Bestehende Datenbank geladen: {self.db.path}")

    # ------------------------------------------------------------ Aufbau
    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("HeaderBar")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(8)

        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_NAME)
        title.setObjectName("AppTitle")
        subtitle = QLabel(APP_SUBTITLE)
        subtitle.setObjectName("AppSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        layout.addLayout(titles)
        layout.addSpacing(10)

        self.db_badge = QLabel(f"● {self.db.path.name}")
        self.db_badge.setObjectName("DbBadge")
        self.db_badge.setToolTip(f"Aktive Datenbank: {self.db.path}")
        layout.addWidget(self.db_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addStretch(1)

        for code in ("T1", "T2", "T3"):
            button = QPushButton(f"Batch {code} laden")
            button.setObjectName("PrimaryButton")
            button.setToolTip(get_batch(code).label)
            button.clicked.connect(lambda _checked=False, c=code: self.load_batch(c))
            layout.addWidget(button)

        all_button = QPushButton("Alle Batches (T1 → T3)")
        all_button.setObjectName("SuccessButton")
        all_button.clicked.connect(self.run_all_batches)
        layout.addWidget(all_button)

        reset_button = QPushButton("DB zurücksetzen")
        reset_button.setObjectName("DangerButton")
        reset_button.clicked.connect(self.reset_database)
        layout.addWidget(reset_button)

        export_button = QPushButton("Exportieren...")
        export_menu = QMenu(export_button)
        for text, kind in (
            ("Markdown-Bericht (.md)", "md"),
            ("HTML-Report (.html)", "html"),
            ("CSV-Paket (Ordner)", "csv"),
            ("SQL-Dump (.sql)", "sql"),
            ("Komplettpaket (alle Formate)", "all"),
        ):
            action = export_menu.addAction(text)
            action.triggered.connect(lambda _checked=False, k=kind: self.export(k))
        export_button.setMenu(export_menu)
        layout.addWidget(export_button)

        layout.addSpacing(18)
        about_button = QPushButton("About / Hilfe")
        about_button.setObjectName("AboutButton")
        about_button.clicked.connect(self.show_about)
        layout.addWidget(about_button)
        return header

    # ------------------------------------------------------------ Aktualisierung
    def refresh_views(self) -> None:
        self.warehouse_tab.refresh(self.last_comparison)
        warnings = [warning for result in self.last_results for warning in result.warnings]
        run_ids = {result.run_id for result in self.last_results}
        self.comparison_tab.set_comparison(self.last_comparison, run_ids, warnings)
        self.staging_tab.refresh_lookups()
        self.report_tab.refresh()
        self._update_stats()

    def _update_stats(self) -> None:
        active = self.db.connection.execute(
            "SELECT COUNT(*) FROM dim_product_scd2 WHERE is_current = 1"
        ).fetchone()[0]
        runs = self.db.connection.execute("SELECT COUNT(DISTINCT run_id) FROM etl_audit_log").fetchone()[0]
        self.stats_label.setText(
            f"Kunden {self.db.row_count(TABLE_CUSTOMER)}  |  "
            f"Produktversionen {self.db.row_count(TABLE_PRODUCT)} ({active} aktiv)  |  "
            f"Standorte {self.db.row_count(TABLE_STORE)}  |  "
            f"Fakten {self.db.row_count(TABLE_FACT)}  |  ETL-Läufe {runs}"
        )

    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.widget(index) is self.report_tab:
            self.report_tab.refresh()

    # ------------------------------------------------------------ ETL-Aktionen
    def execute_batches(self, batches: Sequence[Batch], label: str) -> list[EtlRunResult]:
        """Führt Batches aus, aktualisiert alle Ansichten und liefert die Laufergebnisse."""
        results: list[EtlRunResult] = []
        error: str | None = None
        QApplication.setOverrideCursor(QCursor(Qt.CursorShape.WaitCursor))
        try:
            for batch in batches:
                results.append(self.engine.run_batch(batch))
        except EtlError as exc:
            error = str(exc)
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.critical(self, "ETL-Fehler", error)
        if not results:
            self.refresh_views()
            return []
        self.last_results = results
        self.last_comparison = Comparison(label, results[0].before, results[-1].after)
        self.refresh_views()
        warnings = sum(len(result.warnings) for result in results)
        duration = sum(result.total_duration_ms for result in results)
        message = f"{label} abgeschlossen in {duration:.2f} ms – " + results[-1].summary()
        if warnings:
            message += f" | {warnings} Warnung(en), siehe Tab 4"
        self.statusBar().showMessage(message)
        return results

    def load_batch(self, code: str) -> None:
        prerequisite = BATCH_PREREQUISITES.get(code)
        if prerequisite and prerequisite not in loaded_batch_codes(self.db):
            answer = QMessageBox.question(
                self,
                "Ladereihenfolge",
                f"Batch {prerequisite} wurde noch nicht geladen.\n\n"
                f"Empfohlene Reihenfolge: T1 → T2 → T3. Batch {code} trotzdem laden?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        batch = get_batch(code)
        self.execute_batches([batch], batch.label)
        self.tabs.setCurrentWidget(self.warehouse_tab)

    def run_all_batches(self) -> None:
        self.execute_batches(list(BATCHES), "Alle Batches (T1 → T3)")
        self.tabs.setCurrentWidget(self.warehouse_tab)

    def run_adhoc_batch(self, batch: object) -> None:
        if not isinstance(batch, Batch):
            return
        results = self.execute_batches([batch], f"AD-HOC · {batch.title} (Stichtag {batch.batch_date})")
        if not results:
            return
        result = results[-1]
        if result.warnings:
            self.staging_tab.show_feedback("⚠ " + " ".join(result.warnings))
            QMessageBox.warning(self, "Ad-hoc-Änderung abgewiesen", "\n\n".join(result.warnings))
            return
        if result.total("rows_unchanged") == result.total("rows_read"):
            self.staging_tab.show_feedback("Keine Änderung erkannt – Datensatz ist identisch (idempotent).")
            return
        self.staging_tab.show_feedback("✓ " + result.summary())
        self.tabs.setCurrentWidget(self.warehouse_tab)

    def reset_database(self) -> None:
        answer = QMessageBox.question(
            self,
            "Datenbank zurücksetzen",
            f"Alle Tabellen in {self.db.path.name} werden gelöscht und das leere Schema neu angelegt.\n\nFortfahren?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.db.reset()
        self.last_comparison = None
        self.last_results = []
        self.refresh_views()
        self.model_tab.refresh()
        self.statusBar().showMessage("Datenbank zurückgesetzt – leeres Star Schema angelegt.")

    # ------------------------------------------------------------ Export
    def export(self, kind: str) -> None:
        self.export_dir.mkdir(parents=True, exist_ok=True)
        try:
            written = self._export_with_dialog(kind)
        except OSError as exc:
            QMessageBox.critical(self, "Export fehlgeschlagen", str(exc))
            return
        if not written:
            return
        folder = written[0].parent
        self.statusBar().showMessage(f"Export abgeschlossen: {len(written)} Datei(en) in {folder}")
        box = QMessageBox(self)
        box.setWindowTitle("Export abgeschlossen")
        box.setIcon(QMessageBox.Icon.Information)
        listing = "\n".join(str(path) for path in written[:12])
        if len(written) > 12:
            listing += f"\n… und {len(written) - 12} weitere"
        box.setText(f"{len(written)} Datei(en) geschrieben:\n\n{listing}")
        open_button = box.addButton("Ordner öffnen", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _export_with_dialog(self, kind: str) -> list[Path]:
        if kind in ("md", "html", "sql"):
            filters = {
                "md": ("Markdown-Bericht speichern", "md", "Markdown (*.md)"),
                "html": ("HTML-Report speichern", "html", "HTML (*.html)"),
                "sql": ("SQL-Dump speichern", "sql", "SQL-Skript (*.sql)"),
            }
            title, extension, file_filter = filters[kind]
            suggestion = self.export_dir / (
                default_filename(extension) if kind != "sql" else default_filename(extension).replace("bericht", "dump")
            )
            path_text, _ = QFileDialog.getSaveFileName(self, title, str(suggestion), file_filter)
            if not path_text:
                return []
            path = Path(path_text)
            if path.suffix.lower() != f".{extension}":
                path = path.with_suffix(f".{extension}")
            if kind == "md":
                return [self.exporter.export_markdown(path)]
            if kind == "html":
                return [self.exporter.export_html(path)]
            return [self.exporter.export_sql_dump(path)]
        title = "Zielordner für CSV-Paket wählen" if kind == "csv" else "Zielordner für Komplettpaket wählen"
        directory = QFileDialog.getExistingDirectory(self, title, str(self.export_dir))
        if not directory:
            return []
        if kind == "csv":
            return self.exporter.export_csv_package(Path(directory))
        return self.exporter.export_all(Path(directory))

    # ------------------------------------------------------------ Dialoge
    def show_about(self) -> None:
        AboutDialog(self).exec()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.db.close()
        super().closeEvent(event)
