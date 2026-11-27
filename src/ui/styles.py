"""Farbpalette und Qt-Stylesheet (Dark/Slate-Theme) von Metis."""

from __future__ import annotations

from typing import Final

# Grundfarben (Tailwind-Slate-Skala)
BG_APP: Final[str] = "#0F172A"
BG_PANEL: Final[str] = "#1E293B"
BG_INPUT: Final[str] = "#0B1222"
BG_HOVER: Final[str] = "#273449"
BORDER: Final[str] = "#334155"
TEXT: Final[str] = "#E2E8F0"
TEXT_MUTED: Final[str] = "#94A3B8"
TEXT_DIM: Final[str] = "#64748B"

# Akzente
SKY: Final[str] = "#38BDF8"
EMERALD: Final[str] = "#10B981"
AMBER: Final[str] = "#F59E0B"
VIOLET: Final[str] = "#A78BFA"
ROSE: Final[str] = "#F43F5E"

# Statushervorhebung in den Tabellen (Hintergrund, Vordergrund)
STATUS_INSERT_BG: Final[str] = "#0E3B2E"
STATUS_INSERT_FG: Final[str] = "#6EE7B7"
STATUS_UPDATE_SCD1_BG: Final[str] = "#3D2E0A"
STATUS_UPDATE_SCD1_FG: Final[str] = "#FCD34D"
STATUS_UPDATE_SCD3_BG: Final[str] = "#0C2D48"
STATUS_UPDATE_SCD3_FG: Final[str] = "#7DD3FC"
STATUS_HIST_BG: Final[str] = "#1A2232"
STATUS_HIST_FG: Final[str] = "#64748B"
CHANGED_CELL_BG_SCD1: Final[str] = "#5C430C"
CHANGED_CELL_BG_SCD3: Final[str] = "#11466F"

SCD_COLORS: Final[dict[str, str]] = {
    "SCD 1": AMBER,
    "SCD 2": SKY,
    "SCD 3": VIOLET,
    "FAKT": EMERALD,
    "AUDIT": TEXT_DIM,
}

MONO_FONT_FAMILIES: Final[tuple[str, ...]] = (
    "Cascadia Code",
    "JetBrains Mono",
    "Consolas",
    "DejaVu Sans Mono",
    "Liberation Mono",
    "Monospace",
)

def qt_flags(*flags: object) -> int:
    """Kombiniert Qt-Flags unterschiedlicher Enum-Typen zu einem ``int`` für ``drawText``."""
    combined = 0
    for flag in flags:
        combined |= int(getattr(flag, "value", flag))  # type: ignore[call-overload]
    return combined


APP_STYLESHEET: Final[str] = f"""
QWidget {{
    background-color: {BG_APP};
    color: {TEXT};
    font-size: 10pt;
}}
QMainWindow, QDialog {{
    background-color: {BG_APP};
}}
QToolTip {{
    background-color: {BG_PANEL};
    color: {TEXT};
    border: 1px solid {SKY};
    padding: 4px 6px;
}}
QLabel {{
    background: transparent;
}}
QFrame#HeaderBar {{
    background-color: {BG_INPUT};
    border-bottom: 2px solid {SKY};
}}
QLabel#AppTitle {{
    font-size: 20pt;
    font-weight: 800;
    letter-spacing: 3px;
    color: {SKY};
}}
QLabel#AppSubtitle {{
    color: {TEXT_MUTED};
    font-size: 9pt;
}}
QLabel#DbBadge {{
    background-color: {BG_PANEL};
    color: {EMERALD};
    border: 1px solid {EMERALD};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 9pt;
}}
QLabel#SectionTitle {{
    font-size: 12pt;
    font-weight: 700;
    color: {SKY};
}}
QLabel#Hint {{
    color: {TEXT_MUTED};
}}
QLabel#Legend {{
    border-radius: 9px;
    padding: 3px 10px;
    font-size: 9pt;
}}
QPushButton {{
    background-color: {BG_PANEL};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {BG_HOVER};
    border-color: {SKY};
}}
QPushButton:pressed {{
    background-color: {BG_INPUT};
}}
QPushButton:disabled {{
    color: {TEXT_DIM};
    border-color: {BG_PANEL};
}}
QPushButton#PrimaryButton {{
    background-color: #075985;
    border-color: {SKY};
}}
QPushButton#PrimaryButton:hover {{
    background-color: #0369A1;
}}
QPushButton#SuccessButton {{
    background-color: #065F46;
    border-color: {EMERALD};
}}
QPushButton#SuccessButton:hover {{
    background-color: #047857;
}}
QPushButton#DangerButton {{
    background-color: #4C0519;
    border-color: {ROSE};
}}
QPushButton#DangerButton:hover {{
    background-color: #881337;
}}
QPushButton#AboutButton {{
    background-color: {SKY};
    color: {BG_APP};
    border: none;
    padding: 7px 16px;
    font-weight: 800;
}}
QPushButton#AboutButton:hover {{
    background-color: #7DD3FC;
}}
QPushButton::menu-indicator {{
    subcontrol-origin: padding;
    subcontrol-position: right center;
    right: 6px;
}}
QMenu {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 20px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {BG_HOVER};
    color: {SKY};
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 6px;
    top: -1px;
    background-color: {BG_APP};
}}
QTabBar::tab {{
    background-color: {BG_PANEL};
    color: {TEXT_MUTED};
    border: 1px solid {BORDER};
    border-bottom: none;
    padding: 8px 16px;
    margin-right: 2px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabBar::tab:selected {{
    background-color: {BG_APP};
    color: {SKY};
    border-color: {SKY};
    font-weight: 700;
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT};
}}
QTableWidget, QTableView {{
    background-color: {BG_PANEL};
    alternate-background-color: #222F44;
    gridline-color: {BORDER};
    border: 1px solid {BORDER};
    border-radius: 4px;
    selection-background-color: #075985;
    selection-color: #FFFFFF;
}}
QHeaderView::section {{
    background-color: {BG_INPUT};
    color: {SKY};
    padding: 5px 8px;
    border: none;
    border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
    font-weight: 700;
}}
QTableCornerButton::section {{
    background-color: {BG_INPUT};
    border: none;
}}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QDateEdit {{
    background-color: {BG_INPUT};
    color: {TEXT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    padding: 4px 6px;
    selection-background-color: #075985;
}}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QDateEdit:focus {{
    border-color: {SKY};
}}
QComboBox QAbstractItemView {{
    background-color: {BG_PANEL};
    border: 1px solid {BORDER};
    selection-background-color: #075985;
}}
QPlainTextEdit, QTextEdit, QTextBrowser {{
    background-color: #020617;
    color: #CBD5E1;
    border: 1px solid {BORDER};
    border-radius: 4px;
    selection-background-color: #075985;
}}
QGroupBox {{
    border: 1px solid {BORDER};
    border-radius: 6px;
    margin-top: 14px;
    padding: 10px 8px 8px 8px;
    font-weight: 700;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
    color: {SKY};
}}
QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 3px;
}}
QSplitter::handle:vertical {{
    height: 3px;
}}
QScrollBar:vertical, QScrollBar:horizontal {{
    background: {BG_APP};
    border: none;
    width: 11px;
    height: 11px;
}}
QScrollBar::handle {{
    background: {BORDER};
    border-radius: 5px;
    min-height: 24px;
    min-width: 24px;
}}
QScrollBar::handle:hover {{
    background: {TEXT_DIM};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: none;
}}
QStatusBar {{
    background-color: {BG_INPUT};
    color: {TEXT_MUTED};
    border-top: 1px solid {BORDER};
}}
QCheckBox, QRadioButton {{
    background: transparent;
    spacing: 6px;
}}
"""


def apply_theme(app: object) -> None:
    """Setzt Fusion-Stil, dunkle Palette und Stylesheet auf die ``QApplication``."""
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication

    if not isinstance(app, QApplication):
        raise TypeError("apply_theme erwartet eine QApplication")
    app.setStyle("Fusion")
    palette = QPalette()
    roles: dict[QPalette.ColorRole, str] = {
        QPalette.ColorRole.Window: BG_APP,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: BG_PANEL,
        QPalette.ColorRole.AlternateBase: "#222F44",
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: BG_PANEL,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: "#075985",
        QPalette.ColorRole.HighlightedText: "#FFFFFF",
        QPalette.ColorRole.ToolTipBase: BG_PANEL,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Link: SKY,
        QPalette.ColorRole.PlaceholderText: TEXT_DIM,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(TEXT_DIM))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(TEXT_DIM))
    app.setPalette(palette)
    app.setStyleSheet(APP_STYLESHEET)
