import asyncio
import logging
import os
from pathlib import Path
import signal
import sys
import warnings
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))
os.chdir(PROJECT_ROOT)


def _configure_stdio_for_windowless() -> None:
    """When launched via pythonw.exe, stdout/stderr are None; redirect to logs/jarvis.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    log_dir = PROJECT_ROOT / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = open(log_dir / "jarvis.log", "a", encoding="utf-8", errors="replace", buffering=1)
    if sys.stdout is None:
        sys.stdout = log_file
    if sys.stderr is None:
        sys.stderr = log_file


_configure_stdio_for_windowless()

# Silence noisy third-party logs for a clean terminal UI
warnings.filterwarnings("ignore")
for noisy in ("google", "google_genai", "httpx", "websockets", "urllib3"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

from core.config import SILENCE_SLEEP_SECONDS
from core.live_engine import JarvisLiveEngine
from core.wake_word import WakeWordListener
from gui.events import JarvisEventBus, JarvisState


async def run_jarvis(api_key: str, events: JarvisEventBus) -> None:
    wake_listener = WakeWordListener()
    engine = JarvisLiveEngine(api_key=api_key, events=events)

    while True:
        events.emit(JarvisState.SLEEPING, "Sleeping", level=0.0)
        print("\n[SLEEPING] Say 'Jarvis' or 'Hey Jarvis' to wake me up... (Ctrl+C to exit)", flush=True)
        await wake_listener.wait_for_wake_word()

        events.emit(JarvisState.LISTENING, "Connecting...", level=0.0)
        try:
            await engine.run_awake_session()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"\n[OFFLINE] Connection lost ({exc}). Returning to sleep...", flush=True)
            events.emit(JarvisState.ERROR, "Connection lost", level=0.0)
            await asyncio.sleep(1.5)
            continue

        print(f"\n[OFFLINE] Inactive for {int(SILENCE_SLEEP_SECONDS)}s. Going offline.", flush=True)


def run_with_gui(api_key: str) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    from qasync import QEventLoop
    from gui.orb_window import JarvisOrbWindow
    from gui.tray import JarvisTrayIcon

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    events = JarvisEventBus()
    events.emit(JarvisState.SLEEPING, "Starting...", level=0.0)

    orb = JarvisOrbWindow(events)
    orb.show()

    app_close_event = asyncio.Event()
    app.aboutToQuit.connect(app_close_event.set)

    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = JarvisTrayIcon(
            events=events,
            orb=orb,
            on_quit=app_close_event.set,
            project_root=PROJECT_ROOT,
            on_reset_position=orb._place_bottom_right,
        )
        tray.show()
        orb.set_context_menu_handler(tray.popup_menu)

    app.processEvents()

    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    stop_flag = {"requested": False}

    def _handle_sigint(signum, frame) -> None:
        stop_flag["requested"] = True

    signal.signal(signal.SIGINT, _handle_sigint)

    # Periodic no-op tick lets Windows process Ctrl+C promptly inside Qt's loop
    sig_timer = QTimer()
    sig_timer.setInterval(200)

    def _poll_sigint() -> None:
        if stop_flag["requested"]:
            stop_flag["requested"] = False
            app_close_event.set()

    sig_timer.timeout.connect(_poll_sigint)
    sig_timer.start()

    async def _supervisor() -> None:
        jarvis_task = asyncio.create_task(run_jarvis(api_key, events))
        close_task = asyncio.create_task(app_close_event.wait())
        try:
            done, pending = await asyncio.wait(
                {jarvis_task, close_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

            if jarvis_task in done and not jarvis_task.cancelled():
                exc = jarvis_task.exception()
                if exc:
                    raise exc
        finally:
            sig_timer.stop()
            if tray is not None:
                tray.cleanup()
            orb.close()

    try:
        with loop:
            loop.run_until_complete(_supervisor())
    except KeyboardInterrupt:
        pass
    finally:
        print("\n[OFFLINE] Shutting down JARVIS. Goodbye.", flush=True)


if __name__ == "__main__":
    load_dotenv(PROJECT_ROOT / ".env")
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        raise ValueError("Missing GEMINI_API_KEY in .env")

    if "--cli" in sys.argv[1:]:
        try:
            asyncio.run(run_jarvis(gemini_key, JarvisEventBus()))
        except KeyboardInterrupt:
            print("\n[OFFLINE] Shutting down JARVIS. Goodbye.", flush=True)
    else:
        run_with_gui(gemini_key)
'''import asyncio
import logging
import os
import signal
import sys
import warnings
from dotenv import load_dotenv

# Silence noisy third-party logs for a clean terminal UI
warnings.filterwarnings("ignore")
for noisy in ("google", "google_genai", "httpx", "websockets", "urllib3"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

from core.config import SILENCE_SLEEP_SECONDS
from core.live_engine import JarvisLiveEngine
from core.wake_word import WakeWordListener
from gui.events import JarvisEventBus, JarvisState


async def run_jarvis(api_key: str, events: JarvisEventBus) -> None:
    wake_listener = WakeWordListener()
    engine = JarvisLiveEngine(api_key=api_key, events=events)

    while True:
        events.emit(JarvisState.SLEEPING, "Sleeping", level=0.0)
        print("\n[SLEEPING] Say 'Jarvis' or 'Hey Jarvis' to wake me up... (Ctrl+C to exit)")
        await wake_listener.wait_for_wake_word()

        events.emit(JarvisState.LISTENING, "Connecting...", level=0.0)
        try:
            await engine.run_awake_session()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"\n[OFFLINE] Connection lost ({exc}). Returning to sleep...")
            events.emit(JarvisState.ERROR, "Connection lost", level=0.0)
            await asyncio.sleep(1.5)
            continue

        print(f"\n[OFFLINE] Inactive for {int(SILENCE_SLEEP_SECONDS)}s. Going offline.")


def run_with_gui(api_key: str) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from qasync import QEventLoop
    from gui.orb_window import JarvisOrbWindow

    app = QApplication(sys.argv)
    events = JarvisEventBus()
    events.emit(JarvisState.SLEEPING, "Starting...", level=0.0)

    orb = JarvisOrbWindow(events)
    orb.show()
    app.processEvents()

    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    stop_flag = {"requested": False}

    def _handle_sigint(signum, frame) -> None:
        stop_flag["requested"] = True

    signal.signal(signal.SIGINT, _handle_sigint)

    app_close_event = asyncio.Event()
    app.aboutToQuit.connect(app_close_event.set)

    # Periodic no-op tick lets Windows process Ctrl+C promptly inside Qt's loop
    sig_timer = QTimer()
    sig_timer.setInterval(200)

    def _poll_sigint() -> None:
        if stop_flag["requested"]:
            stop_flag["requested"] = False
            app_close_event.set()

    sig_timer.timeout.connect(_poll_sigint)
    sig_timer.start()

    async def _supervisor() -> None:
        jarvis_task = asyncio.create_task(run_jarvis(api_key, events))
        close_task = asyncio.create_task(app_close_event.wait())
        try:
            done, pending = await asyncio.wait(
                {jarvis_task, close_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

            if jarvis_task in done and not jarvis_task.cancelled():
                exc = jarvis_task.exception()
                if exc:
                    raise exc
        finally:
            sig_timer.stop()
            orb.close()

    try:
        with loop:
            loop.run_until_complete(_supervisor())
    except KeyboardInterrupt:
        pass
    finally:
        print("\n[OFFLINE] Shutting down JARVIS. Goodbye.")


if __name__ == "__main__":
    load_dotenv()
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        raise ValueError("Missing GEMINI_API_KEY in .env")

    if "--cli" in sys.argv[1:]:
        try:
            asyncio.run(run_jarvis(gemini_key, JarvisEventBus()))
        except KeyboardInterrupt:
            print("\n[OFFLINE] Shutting down JARVIS. Goodbye.")
    else:
        run_with_gui(gemini_key)
'''