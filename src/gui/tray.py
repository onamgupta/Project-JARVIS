from collections.abc import Callable
import os
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from gui.events import JarvisEvent, JarvisEventBus, JarvisState
from gui.startup import is_startup_enabled, set_startup_enabled

STATE_ICON_COLORS: dict[JarvisState, tuple[int, int, int]] = {
    JarvisState.SLEEPING: (88, 204, 235),
    JarvisState.LISTENING: (110, 248, 255),
    JarvisState.SPEAKING: (155, 252, 255),
    JarvisState.ACTION: (255, 204, 77),
    JarvisState.ERROR: (255, 110, 110),
}


def build_jarvis_icon(rgb: tuple[int, int, int], size: int = 64) -> QIcon:
    """Render a crisp holographic J.A.R.V.I.S. tray icon in memory (no missing .ico paths)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    c = size / 2.0

    # Dark circular backdrop
    bg = QRadialGradient(QPointF(c, c), c * 0.96)
    bg.setColorAt(0.0, QColor(8, 28, 52, 255))
    bg.setColorAt(0.82, QColor(4, 16, 32, 245))
    bg.setColorAt(1.0, QColor(4, 16, 32, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(bg)
    painter.drawEllipse(QPointF(c, c), c * 0.95, c * 0.95)

    # Outer glowing broken arcs
    outer_r = c * 0.78
    outer_rect = QRectF(c - outer_r, c - outer_r, outer_r * 2, outer_r * 2)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(*rgb, 95), 6.0))
    painter.drawEllipse(outer_rect)
    pen = QPen(QColor(*rgb, 245), 3.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawArc(outer_rect, 20 * 16, 120 * 16)
    painter.drawArc(outer_rect, 195 * 16, 130 * 16)

    # Inner solid luminous ring
    inner_r = c * 0.44
    painter.setPen(QPen(QColor(*rgb, 255), 3.2))
    painter.drawEllipse(QPointF(c, c), inner_r, inner_r)

    # Center core dot
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(235, 252, 255, 255))
    painter.drawEllipse(QPointF(c, c), c * 0.16, c * 0.16)

    painter.end()
    return QIcon(pixmap)


class _TrayBridge(QObject):
    event_received = Signal(object)


class JarvisTrayIcon(QSystemTrayIcon):
    """Windows system tray icon controlling the floating J.A.R.V.I.S. orb and startup toggle."""

    def __init__(
        self,
        events: JarvisEventBus,
        orb: QWidget,
        on_quit: Callable[[], None],
        project_root: Path,
        on_reset_position: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(build_jarvis_icon(STATE_ICON_COLORS[events.state]), orb)
        self.events = events
        self.orb = orb
        self._on_quit = on_quit
        self._project_root = project_root.resolve()
        self._on_reset_position = on_reset_position

        self._last_state: JarvisState = events.state
        self._icon_cache: dict[JarvisState, QIcon] = {
            state: build_jarvis_icon(rgb) for state, rgb in STATE_ICON_COLORS.items()
        }
        self.setIcon(self._icon_cache[self._last_state])

        self._bridge = _TrayBridge()
        self._bridge.event_received.connect(self._apply_event)
        self.events.subscribe(self._on_bus_event)

        self._menu = QMenu()
        self._menu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        self._status_action = QAction("J.A.R.V.I.S — Sleeping", self._menu)
        self._status_action.setEnabled(False)
        self._menu.addAction(self._status_action)
        self._menu.addSeparator()

        self._toggle_orb_action = QAction("Hide Orb", self._menu)
        self._toggle_orb_action.triggered.connect(self._toggle_orb)
        self._menu.addAction(self._toggle_orb_action)

        self._reset_pos_action = QAction("Reset Orb Position", self._menu)
        self._reset_pos_action.triggered.connect(self._reset_position)
        self._menu.addAction(self._reset_pos_action)

        self._menu.addSeparator()

        self._startup_action = QAction("Start with Windows", self._menu)
        self._startup_action.setCheckable(True)
        self._startup_action.triggered.connect(self._toggle_startup)
        self._menu.addAction(self._startup_action)

        self._open_notes_action = QAction("Open Study Notes", self._menu)
        self._open_notes_action.triggered.connect(self._open_study_notes)
        self._menu.addAction(self._open_notes_action)

        self._open_project_action = QAction("Open Project Folder", self._menu)
        self._open_project_action.triggered.connect(self._open_project_folder)
        self._menu.addAction(self._open_project_action)

        self._menu.addSeparator()

        self._quit_action = QAction("Quit JARVIS", self._menu)
        self._quit_action.triggered.connect(self._quit)
        self._menu.addAction(self._quit_action)

        self._menu.aboutToShow.connect(self._sync_menu_state)
        self.setContextMenu(self._menu)
        self.activated.connect(self._on_activated)

        self.setToolTip(f"J.A.R.V.I.S — {events.status or 'Sleeping'}")

    def _on_bus_event(self, event: JarvisEvent) -> None:
        self._bridge.event_received.emit(event)

    def _apply_event(self, event: JarvisEvent) -> None:
        if event.state != self._last_state:
            self._last_state = event.state
            self.setIcon(self._icon_cache[event.state])

        label = event.status or event.state.value.capitalize()
        self._status_action.setText(f"J.A.R.V.I.S — {label}")
        self.setToolTip(f"J.A.R.V.I.S — {label}")

    def _sync_menu_state(self) -> None:
        self._toggle_orb_action.setText("Hide Orb" if self.orb.isVisible() else "Show Orb")
        self._startup_action.setChecked(is_startup_enabled())

    def _toggle_orb(self) -> None:
        if self.orb.isVisible():
            self.orb.hide()
        else:
            self.orb.show()
            self.orb.raise_()

    def _reset_position(self) -> None:
        if self._on_reset_position is not None:
            self._on_reset_position()
        self.orb.show()
        self.orb.raise_()

    def _toggle_startup(self, checked: bool) -> None:
        try:
            enabled = set_startup_enabled(checked, self._project_root)
            self._startup_action.setChecked(enabled)
            msg = (
                "J.A.R.V.I.S will launch silently when you sign in."
                if enabled
                else "Auto-start shortcut removed."
            )
            self.showMessage("J.A.R.V.I.S", msg, QSystemTrayIcon.MessageIcon.Information, 2500)
        except Exception as exc:
            self._startup_action.setChecked(is_startup_enabled())
            self.showMessage(
                "J.A.R.V.I.S Startup Error",
                str(exc),
                QSystemTrayIcon.MessageIcon.Warning,
                3500,
            )

    def _open_study_notes(self) -> None:
        notes_dir = self._project_root / "outputs" / "study"
        target = notes_dir if notes_dir.exists() else self._project_root
        try:
            os.startfile(str(target))
        except Exception as exc:
            self.showMessage("J.A.R.V.I.S", f"Could not open folder: {exc}", QSystemTrayIcon.MessageIcon.Warning, 3000)

    def _open_project_folder(self) -> None:
        try:
            os.startfile(str(self._project_root))
        except Exception as exc:
            self.showMessage("J.A.R.V.I.S", f"Could not open folder: {exc}", QSystemTrayIcon.MessageIcon.Warning, 3000)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._toggle_orb()

    def _quit(self) -> None:
        self._on_quit()

    def popup_menu(self, global_pos: QPoint) -> None:
        self._sync_menu_state()
        self._menu.popup(global_pos)

    def cleanup(self) -> None:
        self.events.unsubscribe(self._on_bus_event)
        self._menu.close()
        self.hide()