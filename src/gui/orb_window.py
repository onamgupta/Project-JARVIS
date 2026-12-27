from pathlib import Path
import math
import signal
import sys
from typing import Callable
from collections.abc import Callable

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget

from gui.events import JarvisEvent, JarvisEventBus, JarvisState

# (core_rgb, glow_rgb, text_rgb)
STATE_COLORS: dict[JarvisState, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    JarvisState.SLEEPING: ((88, 204, 235), (14, 116, 160), (190, 238, 250)),
    JarvisState.LISTENING: ((110, 248, 255), (0, 195, 255), (235, 253, 255)),
    JarvisState.SPEAKING: ((155, 252, 255), (14, 175, 245), (245, 254, 255)),
    JarvisState.ACTION: ((255, 214, 96), (245, 158, 11), (255, 245, 210)),
    JarvisState.ERROR: ((255, 125, 125), (239, 68, 68), (255, 225, 225)),
}


class _EventBridge(QObject):
    """Marshals background-thread event bus callbacks safely onto the Qt GUI thread."""

    event_received = Signal(object)


class JarvisOrbWindow(QWidget):
    """Frameless, translucent, always-on-top holographic J.A.R.V.I.S. HUD orb."""

    def __init__(self, events: JarvisEventBus) -> None:
        super().__init__()
        self.events = events
        self._bridge = _EventBridge()
        self._bridge.event_received.connect(self._apply_event)
        self.events.subscribe(self._on_bus_event)

        self._state: JarvisState = events.state
        self._status: str = events.status or "Sleeping"
        self._target_level: float = 0.0
        self._smooth_level: float = 0.0

        self._phase: float = 0.0
        self._rot_outer: float = 0.0
        self._rot_mid: float = 0.0
        self._rot_inner: float = 0.0
        self._rot_ticks: float = 0.0

        self._opacity: float = 0.60
        self._pill_alpha: float = 1.0
        self._sleep_pill_frames: int = 130  # ~2s after entering SLEEPING, then fades clean
        self._hovered: bool = False
        self._drag_offset: QPoint | None = None
        self._context_menu_handler: Callable[[QPoint], None] | None = None
        self._context_menu_handler: Callable[[QPoint], None] | None = None

        core0, glow0, text0 = STATE_COLORS[self._state]
        self._cur_core = [float(c) for c in core0]
        self._cur_glow = [float(c) for c in glow0]
        self._cur_text = [float(c) for c in text0]

        self._hud_font = QFont()
        self._hud_font.setFamilies(["Bahnschrift", "Consolas", "Segoe UI"])
        self._hud_font.setPointSize(11)
        self._hud_font.setWeight(QFont.Weight.DemiBold)
        self._hud_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.2)

        self._pill_font = QFont("Segoe UI", 9)
        self._pill_font.setWeight(QFont.Weight.Medium)

        self._configure_window()
        self._place_bottom_right()

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60 FPS
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _configure_window(self) -> None:
        self.setWindowTitle("JARVIS HUD")
        self.setFixedSize(264, 294)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _place_bottom_right(self, margin: int = 24) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.right() - self.width() - margin
        y = geo.bottom() - self.height() - margin
        self.move(x, y)

    def _on_bus_event(self, event: JarvisEvent) -> None:
        self._bridge.event_received.emit(event)

    def _apply_event(self, event: JarvisEvent) -> None:
        if event.state != self._state and event.state == JarvisState.SLEEPING:
            self._sleep_pill_frames = 140
        self._state = event.state
        if event.status:
            self._status = event.status
        self._target_level = event.level

    def _tick(self) -> None:
        # Smooth audio envelope (fast rise, gentle fall)
        blend = 0.36 if self._target_level > self._smooth_level else 0.14
        self._smooth_level += (self._target_level - self._smooth_level) * blend

        speed_mult = {
            JarvisState.SLEEPING: 0.30,
            JarvisState.LISTENING: 1.00 + self._smooth_level * 0.9,
            JarvisState.SPEAKING: 1.45 + self._smooth_level * 1.1,
            JarvisState.ACTION: 2.35,
            JarvisState.ERROR: 1.60,
        }[self._state]

        self._phase += 0.045 * max(0.75, speed_mult)
        self._rot_outer = (self._rot_outer + 0.35 * speed_mult) % 360.0
        self._rot_mid = (self._rot_mid - 0.24 * speed_mult) % 360.0
        self._rot_inner = (self._rot_inner + 0.65 * speed_mult) % 360.0
        self._rot_ticks = (self._rot_ticks - 0.12 * speed_mult) % 360.0

        target_core, target_glow, target_text = STATE_COLORS[self._state]
        for i in range(3):
            self._cur_core[i] += (target_core[i] - self._cur_core[i]) * 0.12
            self._cur_glow[i] += (target_glow[i] - self._cur_glow[i]) * 0.12
            self._cur_text[i] += (target_text[i] - self._cur_text[i]) * 0.12

        # Keep the HUD visible even while sleeping (dimmer), full brightness when active/hovered
        target_opacity = 0.56 if (self._state == JarvisState.SLEEPING and not self._hovered) else 1.0
        self._opacity += (target_opacity - self._opacity) * 0.10

        if self._state == JarvisState.SLEEPING and not self._hovered:
            if self._sleep_pill_frames > 0:
                self._sleep_pill_frames -= 1
                target_pill = 0.88
            else:
                target_pill = 0.0
        else:
            target_pill = 1.0
        self._pill_alpha += (target_pill - self._pill_alpha) * 0.12

        self.update()

    @staticmethod
    def _draw_glow_arc(
        painter: QPainter,
        radius: float,
        start_deg: float,
        span_deg: float,
        core_rgb: tuple[int, int, int],
        glow_rgb: tuple[int, int, int],
        width: float,
        alpha_scale: float,
        cap: Qt.PenCapStyle = Qt.PenCapStyle.FlatCap,
    ) -> None:
        """Draws a layered neon arc using soft outer bloom + crisp bright core."""
        rect = QRectF(-radius, -radius, radius * 2.0, radius * 2.0)
        start_16 = int(start_deg * 16)
        span_16 = int(span_deg * 16)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        passes = (
            (glow_rgb, width * 3.4, int(36 * alpha_scale)),
            (glow_rgb, width * 1.9, int(85 * alpha_scale)),
            (core_rgb, width, int(238 * alpha_scale)),
        )
        for rgb, pen_w, alpha in passes:
            if alpha <= 2:
                continue
            pen = QPen(QColor(*rgb, min(255, alpha)), pen_w)
            pen.setCapStyle(cap)
            painter.setPen(pen)
            painter.drawArc(rect, start_16, span_16)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        cx = self.width() / 2.0
        cy = 126.0

        core_rgb = tuple(int(max(0, min(255, v))) for v in self._cur_core)
        glow_rgb = tuple(int(max(0, min(255, v))) for v in self._cur_glow)
        text_rgb = tuple(int(max(0, min(255, v))) for v in self._cur_text)

        breath = math.sin(self._phase)
        audio_boost = self._smooth_level
        if self._state == JarvisState.SPEAKING:
            audio_boost = max(audio_boost, 0.05)
        elif self._state == JarvisState.ACTION:
            audio_boost = max(audio_boost, 0.22 + 0.14 * abs(math.sin(self._phase * 1.5)))

        a = self._opacity
        pulse_scale = 1.0 + breath * 0.012 + audio_boost * 0.032

        painter.save()
        painter.translate(cx, cy)

        # 0. Translucent dark sci-fi backdrop disc so neon rings & text pop over any wallpaper
        backdrop_r = 104.0
        backdrop = QRadialGradient(QPointF(0.0, 0.0), backdrop_r)
        backdrop.setColorAt(0.0, QColor(4, 18, 34, int(222 * a)))
        backdrop.setColorAt(0.55, QColor(3, 14, 28, int(175 * a)))
        backdrop.setColorAt(0.86, QColor(2, 10, 22, int(85 * a)))
        backdrop.setColorAt(1.0, QColor(*glow_rgb, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(backdrop)
        painter.drawEllipse(QPointF(0.0, 0.0), backdrop_r, backdrop_r)

        # Subtle ambient cyan halo behind the core ring
        core_glow_r = 68.0 * pulse_scale
        core_bloom = QRadialGradient(QPointF(0.0, 0.0), core_glow_r)
        core_bloom.setColorAt(0.45, QColor(*glow_rgb, int((35 + 45 * audio_boost) * a)))
        core_bloom.setColorAt(0.72, QColor(*core_rgb, int((48 + 52 * audio_boost) * a)))
        core_bloom.setColorAt(1.0, QColor(*glow_rgb, 0))
        painter.setBrush(core_bloom)
        painter.drawEllipse(QPointF(0.0, 0.0), core_glow_r, core_glow_r)

        # 1. Outer fine guide circle + thick asymmetric glowing arcs + dot & square pips
        painter.save()
        painter.rotate(self._rot_outer)

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(*glow_rgb, int(75 * a)), 0.9))
        painter.drawEllipse(QPointF(0.0, 0.0), 94.0, 94.0)
        painter.setPen(QPen(QColor(*core_rgb, int(60 * a)), 0.7))
        painter.drawEllipse(QPointF(0.0, 0.0), 89.5, 89.5)

        outer_arcs = (
            (18.0, 44.0, 2.8),
            (116.0, 46.0, 2.8),
            (256.0, 86.0, 3.1),
            (196.0, 28.0, 1.9),
        )
        for st, sp, w in outer_arcs:
            self._draw_glow_arc(painter, 92.5, st, sp, core_rgb, glow_rgb, w, a)

        # Dotted arc along upper edge
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*core_rgb, int(195 * a)))
        for i in range(9):
            ang = 86.0 + i * 3.1
            painter.save()
            painter.rotate(ang)
            painter.drawEllipse(QPointF(0.0, -90.0), 1.0, 1.0)
            painter.restore()

        # Small floating square pips along bottom-right arc (signature HUD detail)
        for i in range(7):
            ang = 22.0 + i * 5.2
            painter.save()
            painter.rotate(ang)
            pip_alpha = int((130 + (i % 2) * 70) * a)
            painter.setBrush(QColor(*core_rgb, min(255, pip_alpha)))
            painter.drawRect(QRectF(87.0, -1.3, 2.6, 2.6))
            painter.restore()

        painter.restore()

        # 2. Mid technical ring (hollow capsule arrays + segmented left audio meter)
        painter.save()
        painter.rotate(self._rot_mid)

        # Hairline framing circle at r=76
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(*core_rgb, int(105 * a)), 1.0))
        painter.drawEllipse(QPointF(0.0, 0.0), 77.0, 77.0)

        # Accent thin bright arcs on top-left and bottom-right
        self._draw_glow_arc(painter, 77.0, 128.0, 70.0, core_rgb, glow_rgb, 1.4, a * 0.9)
        self._draw_glow_arc(painter, 77.0, 316.0, 56.0, core_rgb, glow_rgb, 1.2, a * 0.78)

        # Hollow rounded capsule arrays (upper-right & lower-left)
        capsule_r = 63.5
        capsule_groups = (
            range(-72, 16, 7),    # upper-right cluster
            range(108, 174, 7),   # bottom-left cluster
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for group in capsule_groups:
            for idx, deg in enumerate(group):
                painter.save()
                painter.rotate(float(deg))
                cap_alpha = int((125 + 65 * abs(math.sin(self._phase + idx * 0.35))) * a)
                painter.setPen(QPen(QColor(*core_rgb, min(255, cap_alpha)), 1.0))
                painter.drawRoundedRect(QRectF(capsule_r - 3.9, -1.9, 7.8, 3.8), 1.9, 1.9)
                painter.restore()

        # Left-side segmented power / voice meter (centered at 180 deg = left)
        num_bars = 14
        bar_span = 58.0
        start_bar = 180.0 - bar_span / 2.0
        step_bar = bar_span / (num_bars - 1)
        active_level = max(0.28 + 0.16 * abs(breath), audio_boost)

        # Bracket framing the left meter
        self._draw_glow_arc(painter, 71.5, 148.0, 64.0, core_rgb, glow_rgb, 1.2, a * 0.85)
        self._draw_glow_arc(painter, 60.0, 149.0, 62.0, core_rgb, glow_rgb, 1.0, a * 0.65)

        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(num_bars):
            deg = start_bar + i * step_bar
            dist_from_center = abs(i - (num_bars - 1) / 2.0) / ((num_bars - 1) / 2.0)
            if self._state == JarvisState.ACTION:
                scan_pos = (math.sin(self._phase * 2.2) + 1.0) / 2.0 * (num_bars - 1)
                lit = max(0.18, 1.0 - abs(i - scan_pos) / 3.4)
            else:
                lit = 1.0 if (1.0 - dist_from_center * 0.82) <= active_level + 0.32 else 0.24

            painter.save()
            painter.rotate(deg)
            bar_color = QColor(*core_rgb, int(min(255, (65 + 190 * lit) * a)))
            painter.setBrush(bar_color)
            painter.drawRect(QRectF(61.8, -1.35, 8.2, 2.7))
            painter.restore()

        painter.restore()

        # 3. Fine compass radial tick ring (r=52..57)
        painter.save()
        painter.rotate(self._rot_ticks)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(*core_rgb, int(115 * a)), 0.9))
        painter.drawEllipse(QPointF(0.0, 0.0), 53.0, 53.0)

        for i in range(72):
            deg = i * 5.0
            major = (i % 6 == 0)
            t_len = 5.4 if major else 2.8
            t_alpha = int((195 if major else 115) * a)
            painter.save()
            painter.rotate(deg)
            painter.setPen(QPen(QColor(*core_rgb, t_alpha), 1.15 if major else 0.8))
            painter.drawLine(QPointF(53.0, 0.0), QPointF(53.0 + t_len, 0.0))
            painter.restore()
        painter.restore()

        # 4. Inner bright glowing core ring (scaled subtly with voice/breath)
        painter.save()
        painter.scale(pulse_scale, pulse_scale)
        painter.rotate(self._rot_inner)

        # Continuous luminous core ring
        self._draw_glow_arc(painter, 43.0, 0.0, 360.0, core_rgb, glow_rgb, 2.3, a)

        # Brighter segmented inner highlight arcs
        self._draw_glow_arc(painter, 46.8, 12.0, 120.0, text_rgb, core_rgb, 1.9, a * 0.95, Qt.PenCapStyle.RoundCap)
        self._draw_glow_arc(painter, 46.8, 168.0, 112.0, text_rgb, core_rgb, 1.7, a * 0.9, Qt.PenCapStyle.RoundCap)
        self._draw_glow_arc(painter, 38.8, 60.0, 90.0, core_rgb, glow_rgb, 1.0, a * 0.7)
        self._draw_glow_arc(painter, 38.8, 240.0, 75.0, core_rgb, glow_rgb, 1.0, a * 0.7)

        painter.restore()

        # 5. Center crisp glowing "J.A.R.V.I.S" label
        painter.setFont(self._hud_font)
        label = "J.A.R.V.I.S"
        text_rect = QRectF(-44.0, -14.0, 88.0, 28.0)

        # Soft glow passes
        painter.setPen(QColor(*glow_rgb, int(95 * a)))
        for ox, oy in ((-0.8, 0.0), (0.8, 0.0), (0.0, -0.8), (0.0, 0.8)):
            painter.drawText(text_rect.translated(ox, oy), Qt.AlignmentFlag.AlignCenter, label)

        painter.setPen(QColor(*text_rgb, int(248 * a)))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, label)

        painter.restore()

        # 6. Sleek HUD status pill underneath
        if self._pill_alpha > 0.02 and self._status:
            painter.setFont(self._pill_font)
            fm = QFontMetrics(self._pill_font)

            max_text_w = self.width() - 48
            text = fm.elidedText(self._status, Qt.TextElideMode.ElideMiddle, max_text_w)
            text_w = fm.horizontalAdvance(text)

            pill_w = min(self.width() - 20, max(82, text_w + 30))
            pill_h = 26.0
            pill_x = cx - pill_w / 2.0
            pill_y = 248.0
            pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)

            bg_alpha = int(208 * self._pill_alpha)
            border_alpha = int((125 if self._state != JarvisState.SLEEPING else 65) * self._pill_alpha)
            txt_alpha = int(242 * self._pill_alpha)

            painter.setBrush(QColor(5, 18, 34, bg_alpha))
            painter.setPen(QPen(QColor(*core_rgb, border_alpha), 1.0))
            painter.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)

            # Tiny glowing side status dot inside pill
            dot_x = pill_x + 11.0
            dot_y = pill_y + pill_h / 2.0
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(*core_rgb, int(235 * self._pill_alpha)))
            painter.drawEllipse(QPointF(dot_x, dot_y), 2.6, 2.6)

            painter.setPen(QColor(235, 248, 255, txt_alpha))
            painter.drawText(
                QRectF(pill_x + 18.0, pill_y, pill_w - 26.0, pill_h),
                Qt.AlignmentFlag.AlignCenter,
                text,
            )

    def enterEvent(self, event) -> None:
        self._hovered = True
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_context_menu_handler(self, handler: Callable[[QPoint], None]) -> None:
        self._context_menu_handler = handler

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        if self._context_menu_handler is not None:
            self.activateWindow()
            self._context_menu_handler(event.globalPos())
            event.accept()
            return
        super().contextMenuEvent(event)

    def closeEvent(self, event) -> None:
        self._timer.stop()
        self.events.unsubscribe(self._on_bus_event)
        super().closeEvent(event)


def _run_demo() -> None:
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    bus = JarvisEventBus()
    orb = JarvisOrbWindow(bus)
    orb.show()

    steps = [
        (JarvisState.SLEEPING, "Sleeping", 0.0),
        (JarvisState.LISTENING, "Listening...", 0.0),
        (JarvisState.LISTENING, "Hearing you...", 0.72),
        (JarvisState.ACTION, "Thinking (qwen4-35b-a3b)...", 0.0),
        (JarvisState.ACTION, "Writing BubbleSort.java...", 0.0),
        (JarvisState.SPEAKING, "Speaking...", 0.62),
        (JarvisState.ERROR, "Action failed", 0.0),
    ]
    idx = {"i": 0}

    def advance() -> None:
        state, text, lvl = steps[idx["i"] % len(steps)]
        bus.emit(state, text, level=lvl)
        idx["i"] += 1

    advance()
    demo_timer = QTimer()
    demo_timer.setInterval(2600)
    demo_timer.timeout.connect(advance)
    demo_timer.start()

    print("J.A.R.V.I.S HUD demo running! Drag it anywhere on screen. Press Ctrl+C to stop.")
    sys.exit(app.exec())


if __name__ == "__main__":
    _run_demo()