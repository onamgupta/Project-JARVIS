import json
import time
from core.config import BASE_SYSTEM_INSTRUCTION, MEMORY_DIR, SESSION_STATE_PATH

HANDLE_MAX_AGE_SECONDS = 3300  # 55 mins (safe buffer under the 1-hour server limit)


class SessionMemory:
    def __init__(self) -> None:
        MEMORY_DIR.mkdir(exist_ok=True)
        self.handle: str | None = None
        self.handle_updated_at: float = 0.0
        self.transcript: list[dict[str, str]] = []
        self._load()

    def _load(self) -> None:
        if not SESSION_STATE_PATH.exists():
            return
        try:
            data = json.loads(SESSION_STATE_PATH.read_text(encoding="utf-8"))
            self.handle = data.get("handle")
            self.handle_updated_at = data.get("handle_updated_at", 0.0)
            self.transcript = data.get("transcript", [])[-20:]
        except Exception:
            pass

    def save(self) -> None:
        payload = {
            "handle": self.handle,
            "handle_updated_at": self.handle_updated_at,
            "transcript": self.transcript[-20:],
        }
        SESSION_STATE_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def get_valid_handle(self) -> str | None:
        if self.handle and (time.time() - self.handle_updated_at) < HANDLE_MAX_AGE_SECONDS:
            return self.handle
        return None

    def update_handle(self, new_handle: str) -> None:
        self.handle = new_handle
        self.handle_updated_at = time.time()
        self.save()

    def clear_handle(self) -> None:
        self.handle = None
        self.handle_updated_at = 0.0
        self.save()

    def add_turn(self, role: str, text: str) -> None:
        cleaned = text.strip()
        if not cleaned:
            return
        self.transcript.append({"role": role, "text": cleaned})
        self.transcript = self.transcript[-20:]
        self.save()

    def build_system_instruction(self, using_resumption_handle: bool) -> str:
        """If starting fresh (handle expired), inject recent transcript so context continues."""
        if using_resumption_handle or not self.transcript:
            return BASE_SYSTEM_INSTRUCTION
        history = "\n".join(f"{t['role']}: {t['text']}" for t in self.transcript[-12:])
        return (
            f"{BASE_SYSTEM_INSTRUCTION}\n\n"
            f"Previous conversation before you went to sleep (continue seamlessly from here):\n"
            f"{history}"
        )