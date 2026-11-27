"""Programmatisch gezeichnetes Startbild (Splash Screen) von Metis."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QSplashScreen

from src.config import APP_NAME, APP_SUBTITLE, APP_VERSION, COURSE_MODULE, SPLASH_DURATION_MS
from src.ui.styles import BG_APP, EMERALD, SKY, TEXT, TEXT_MUTED, qt_flags

SPLASH_WIDTH: Final[int] = 760
SPLASH_HEIGHT: Final[int] = 440
TICK_MS: Final[int] = 30

STATUS_MESSAGES: Final[tuple[str, ...]] = (
    "Initialisiere SQLite-Engine...",
    "Lade SCD-Transformationsregeln...",
    "Bereite Testdaten-Batches vor...",
)

UI_FONT_FAMILIES: Final[list[str]] = ["Segoe UI", "Inter", "Helvetica Neue", "Noto Sans", "DejaVu Sans", "Arial"]


def _font(point_size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(UI_FONT_FAMILIES)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


def _lerp(a: QPointF, b: QPointF, t: float) -> QPointF:
    return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)


def _draw_face(painter: QPainter, corners: tuple[QPointF, QPointF, QPointF, QPointF], fill: QColor) -> None:
    """Zeichnet eine Würfelfläche mit 3×3-Datenraster."""
    a, b, c, d = corners
    painter.setBrush(QBrush(fill))
    painter.setPen(QPen(QColor(226, 232, 240, 210), 1.6))
    painter.drawPolygon(QPolygonF([a, b, c, d]))
    painter.setPen(QPen(QColor(15, 23, 42, 150), 1.0))
    for step in (1 / 3, 2 / 3):
        painter.drawLine(_lerp(a, b, step), _lerp(d, c, step))
        painter.drawLine(_lerp(a, d, step), _lerp(b, c, step))


def draw_cube_logo(painter: QPainter, center: QPointF, size: float) -> None:
    """Isometrischer Data-Warehouse-Würfel mit sternförmig angebundenen Dimensionen."""
    cx, cy = center.x(), center.y()
    dx = size * 0.866
    top = QPointF(cx, cy - size)
    upper_right = QPointF(cx + dx, cy - size / 2)
    lower_right = QPointF(cx + dx, cy + size / 2)
    bottom = QPointF(cx, cy + size)
    lower_left = QPointF(cx - dx, cy + size / 2)
    upper_left = QPointF(cx - dx, cy - size / 2)
    middle = QPointF(cx, cy)

    glow = QRadialGradient(center, size * 2.1)
    glow.setColorAt(0.0, QColor(56, 189, 248, 70))
    glow.setColorAt(1.0, QColor(56, 189, 248, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(glow))
    painter.drawEllipse(center, size * 2.1, size * 2.1)

    nodes = (
        QPointF(cx - size * 1.75, cy - size * 0.95),
        QPointF(cx + size * 1.75, cy - size * 0.95),
        QPointF(cx - size * 1.6, cy + size * 1.25),
        QPointF(cx + size * 1.6, cy + size * 1.25),
    )
    node_colors = (QColor(SKY), QColor(EMERALD), QColor("#A78BFA"), QColor("#F59E0B"))
    painter.setPen(QPen(QColor(148, 163, 184, 120), 1.4, Qt.PenStyle.DashLine))
    for node in nodes:
        painter.drawLine(node, middle)
    for node, color in zip(nodes, node_colors, strict=True):
        painter.setPen(QPen(color, 2.0))
        painter.setBrush(QBrush(QColor(BG_APP)))
        painter.drawEllipse(node, size * 0.17, size * 0.17)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(color))
        painter.drawEllipse(node, size * 0.07, size * 0.07)

    _draw_face(painter, (top, upper_right, middle, upper_left), QColor(56, 189, 248, 235))
    _draw_face(painter, (upper_left, middle, bottom, lower_left), QColor(16, 185, 129, 225))
    _draw_face(painter, (middle, upper_right, lower_right, bottom), QColor(3, 105, 161, 235))


def render_logo_pixmap(size: int) -> QPixmap:
    """Quadratisches Würfel-Logo mit transparentem Hintergrund (Fenster-Icon, About-Dialog)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw_cube_logo(painter, QPointF(size / 2, size / 2), size * 0.24)
    painter.end()
    return pixmap


def render_splash_background(width: int, height: int, device_pixel_ratio: float) -> QPixmap:
    """Erzeugt das statische Startbild vollständig per QPainter."""
    pixmap = QPixmap(int(width * device_pixel_ratio), int(height * device_pixel_ratio))
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(QColor(BG_APP))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    background = QLinearGradient(0, 0, width, height)
    background.setColorAt(0.0, QColor(BG_APP))
    background.setColorAt(1.0, QColor("#111C36"))
    painter.fillRect(QRectF(0, 0, width, height), QBrush(background))

    painter.setPen(QPen(QColor(51, 65, 85, 70), 1.0))
    for x in range(0, width, 32):
        painter.drawLine(x, 0, x, height)
    for y in range(0, height, 32):
        painter.drawLine(0, y, width, y)

    accent = QLinearGradient(0, 0, width, 0)
    accent.setColorAt(0.0, QColor(SKY))
    accent.setColorAt(1.0, QColor(EMERALD))
    painter.fillRect(QRectF(0, 0, width, 4), QBrush(accent))

    draw_cube_logo(painter, QPointF(190, 200), 78)

    painter.setPen(QColor(TEXT))
    title_font = _font(52, QFont.Weight.Black)
    title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 10)
    painter.setFont(title_font)
    painter.drawText(
        QRectF(360, 92, 380, 84),
        qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
        APP_NAME.upper(),
    )

    painter.fillRect(QRectF(364, 182, 72, 3), QBrush(accent))

    painter.setPen(QColor(SKY))
    painter.setFont(_font(12.5, QFont.Weight.DemiBold))
    painter.drawText(
        QRectF(364, 196, 370, 56),
        qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignTop, Qt.TextFlag.TextWordWrap),
        APP_SUBTITLE,
    )
    painter.setPen(QColor(TEXT_MUTED))
    painter.setFont(_font(10))
    painter.drawText(
        QRectF(364, 258, 370, 22),
        qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
        f"SCD Typ 1 · Typ 2 · Typ 3  |  {COURSE_MODULE}",
    )

    badge = QRectF(364, 290, 74, 24)
    path = QPainterPath()
    path.addRoundedRect(badge, 12, 12)
    painter.fillPath(path, QBrush(QColor(16, 185, 129, 50)))
    painter.setPen(QPen(QColor(EMERALD), 1.2))
    painter.drawPath(path)
    painter.setFont(_font(9.5, QFont.Weight.Bold))
    painter.drawText(badge, qt_flags(Qt.AlignmentFlag.AlignCenter), f"v{APP_VERSION}")

    painter.setPen(QPen(QColor(51, 65, 85), 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(0.5, 0.5, width - 1, height - 1))
    painter.end()
    return pixmap


class MetisSplash(QSplashScreen):
    """Rahmenloses Startbild mit animierter Fortschrittsleiste (exakt ``duration_ms``)."""

    completed = Signal()

    def __init__(self, duration_ms: int = SPLASH_DURATION_MS) -> None:
        screen = QGuiApplication.primaryScreen()
        ratio = screen.devicePixelRatio() if screen is not None else 1.0
        super().__init__(render_splash_background(SPLASH_WIDTH, SPLASH_HEIGHT, ratio))
        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self._duration_ms: int = max(1, duration_ms)
        self._progress: float = 0.0
        self._message: str = STATUS_MESSAGES[0]
        self._elapsed = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.setInterval(TICK_MS)
        self._ticker.timeout.connect(self._tick)
        self._finish_timer = QTimer(self)
        self._finish_timer.setSingleShot(True)
        self._finish_timer.timeout.connect(self._complete)

    def start(self) -> None:
        """Zeigt das Startbild zentriert an und startet Animation und 5-Sekunden-Timer."""
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geometry = screen.availableGeometry()
            self.move(
                geometry.x() + (geometry.width() - SPLASH_WIDTH) // 2,
                geometry.y() + (geometry.height() - SPLASH_HEIGHT) // 2,
            )
        self.show()
        self.raise_()
        self._elapsed.start()
        self._ticker.start()
        self._finish_timer.start(self._duration_ms)

    @property
    def progress(self) -> float:
        return self._progress

    def _tick(self) -> None:
        self._progress = min(1.0, self._elapsed.elapsed() / self._duration_ms)
        index = min(len(STATUS_MESSAGES) - 1, int(self._progress * len(STATUS_MESSAGES)))
        self._message = STATUS_MESSAGES[index]
        self.repaint()

    def _complete(self) -> None:
        self._ticker.stop()
        self._progress = 1.0
        self._message = "Bereit."
        self.repaint()
        self.completed.emit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Klicks schließen das Startbild nicht vorzeitig (feste Anzeigedauer)."""
        event.accept()

    def drawContents(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(48, SPLASH_HEIGHT - 52, SPLASH_WIDTH - 96, 8)

        painter.setPen(QColor(TEXT_MUTED))
        painter.setFont(_font(9.5))
        painter.drawText(
            QRectF(track.left(), track.top() - 26, track.width() - 60, 20),
            qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
            self._message,
        )
        painter.setPen(QColor(SKY))
        painter.setFont(_font(9.5, QFont.Weight.Bold))
        painter.drawText(
            QRectF(track.right() - 60, track.top() - 26, 60, 20),
            qt_flags(Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignVCenter),
            f"{int(self._progress * 100)} %",
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(30, 41, 59)))
        painter.drawRoundedRect(track, 4, 4)
        if self._progress > 0:
            filled = QRectF(track.left(), track.top(), max(8.0, track.width() * self._progress), track.height())
            gradient = QLinearGradient(track.left(), 0, track.right(), 0)
            gradient.setColorAt(0.0, QColor(SKY))
            gradient.setColorAt(1.0, QColor(EMERALD))
            painter.setBrush(QBrush(gradient))
            painter.drawRoundedRect(filled, 4, 4)

        painter.setPen(QColor(100, 116, 139))
        painter.setFont(_font(8.5))
        painter.drawText(
            QRectF(track.left(), track.bottom() + 10, track.width(), 18),
            qt_flags(Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignVCenter),
            "SQLite · PySide6 · Star Schema · ETL Audit Trail",
        )
