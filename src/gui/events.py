from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
import threading
import time


class JarvisState(str, Enum):
    SLEEPING = "SLEEPING"
    LISTENING = "LISTENING"
    SPEAKING = "SPEAKING"
    ACTION = "ACTION"
    ERROR = "ERROR"


@dataclass(frozen=True)
class JarvisEvent:
    state: JarvisState
    status: str = ""
    level: float = 0.0   # Normalized audio intensity (0.0 - 1.0)
    detail: str = ""     # Optional tool name or context
    timestamp: float = 0.0


def normalize_rms(rms: float, floor: float = 0.002, ceiling: float = 0.06) -> float:
    """Convert raw audio RMS into a smooth 0.0 - 1.0 value for orb pulsing."""
    if rms <= floor:
        return 0.0
    return min(1.0, (rms - floor) / max(1e-6, ceiling - floor))


def format_action_status(tool_name: str, args: dict | None = None) -> str:
    """Convert a tool call into a short status caption for the orb pill."""
    args = args or {}
    filename = str(args.get("filename") or "").strip()
    folder = str(args.get("folder_name") or args.get("dest_folder") or "").strip()

    mapping = {
        "look_at_screen": "Looking at screen...",
        "ask_deep_brain": "Deep thinking...",
        "generate_code_file": f"Writing {filename}..." if filename else "Writing code...",
        "create_folder": f"Creating {folder}..." if folder else "Creating folder...",
        "list_files": "Checking files...",
        "move_files": f"Moving to {folder}..." if folder else "Moving files...",
        "rename_item": "Renaming item...",
        "run_code_file": f"Running {filename}..." if filename else "Running code...",
        "remember_fact": "Saving to memory...",
        "forget_fact": "Updating memory...",
        "add_note": "Saving note...",
        "get_notes": "Reading notes...",
        "delete_note": "Deleting note...",
    }
    if tool_name in mapping:
        return mapping[tool_name]
    pretty = tool_name.replace("_", " ").strip().capitalize()
    return f"{pretty}..." if pretty else "Working..."


EventListener = Callable[[JarvisEvent], None]


class JarvisEventBus:
    """Thread-safe event bridge decoupling core voice/tool logic from the Qt GUI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._listeners: list[EventListener] = []
        self._state: JarvisState = JarvisState.SLEEPING
        self._status: str = "Sleeping"
        self._level: float = 0.0
        self._detail: str = ""
        self._last_level_emit: float = 0.0

    @property
    def state(self) -> JarvisState:
        with self._lock:
            return self._state

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def subscribe(self, listener: EventListener) -> None:
        with self._lock:
            if listener not in self._listeners:
                self._listeners.append(listener)

    def unsubscribe(self, listener: EventListener) -> None:
        with self._lock:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def emit(
        self,
        state: JarvisState | None = None,
        status: str | None = None,
        level: float | None = None,
        detail: str | None = None,
    ) -> None:
        with self._lock:
            if state is not None:
                if state != self._state and detail is None:
                    self._detail = ""
                self._state = state
            if status is not None:
                self._status = status
            if level is not None:
                self._level = max(0.0, min(1.0, float(level)))
            if detail is not None:
                self._detail = detail
            event = JarvisEvent(
                state=self._state,
                status=self._status,
                level=self._level,
                detail=self._detail,
                timestamp=time.monotonic(),
            )
            listeners = list(self._listeners)

        for listener in listeners:
            try:
                listener(event)
            except Exception:
                pass

    def emit_level(
        self,
        rms: float,
        floor: float = 0.002,
        ceiling: float = 0.06,
        min_interval: float = 0.04,
    ) -> None:
        """Throttle high-frequency RMS updates (~25 FPS max) without altering state."""
        now = time.monotonic()
        with self._lock:
            if now - self._last_level_emit < min_interval:
                return
            self._last_level_emit = now
            self._level = normalize_rms(rms, floor=floor, ceiling=ceiling)
            event = JarvisEvent(
                state=self._state,
                status=self._status,
                level=self._level,
                detail=self._detail,
                timestamp=now,
            )
            listeners = list(self._listeners)

        for listener in listeners:
            try:
                listener(event)
            except Exception:
                pass