# Project JARVIS — Learning & Build Roadmap

## Phase 1: Environment & Gemini Live Text-to-Text — [COMPLETED]
- [x] Python virtual environment (`.venv`), `.env` security, and Git/GitHub workflow.
- [x] `google-genai` SDK setup and modular `src/` architecture.
- [x] Built real-time **text-to-text** conversation loop on the Gemini Live API using `asyncio`.

## Phase 2: Real-Time Voice & Audio Engineering — [COMPLETED]
- [x] `asyncio` concurrent tasks (mic loop, speaker loop, receive loop, watchdog).
- [x] Gemini Live API bidirectional audio streaming (`16kHz` PCM in / `24kHz` PCM out).
- [x] Windows WASAPI vs MME audio drivers, RMS loudness, and anti-aliased resampling (`scipy.signal.resample_poly`).
- [x] Zero-quota wake-word detection (`SpeechRecognition`) and adaptive speech gating / echo protection.
- [x] 15-second auto-sleep lifecycle with short-term session context carry-over.

## Phase 3: Agentic Tools & Multimodal Vision — [COMPLETED]
- [x] Gemini Live Function Calling (`Tool`, `FunctionDeclaration`, `FunctionResponse`).
- [x] Windows OS automation (`subprocess`, `webbrowser`, `ctypes` virtual keys, PowerShell clipboard).
- [x] System telemetry (`psutil`) and custom multi-app routines (`coding_mode`, `gaming_mode`, `study_mode`).
- [x] Real-time Screen Vision (`Pillow` `ImageGrab` -> compressed JPEG -> Live video input).

## Phase 4: Persistent Long-Term Memory — [UP NEXT]
- [ ] Save user facts, preferences, notes, and reminders to local JSON/SQLite (`src/memory/`).
- [ ] Add `remember_fact` / `recall_memory` tools so JARVIS remembers things across restarts.
- [ ] Clean up unused experimental files (`session_memory.py`, `voice_guard.py`) or integrate them properly.

## Phase 5: Desktop HUD / GUI & Polish — [PLANNED]
- [ ] Build a sleek floating desktop orb/HUD (`src/gui/`) showing live states: `SLEEPING`, `LISTENING`, `SPEAKING`, `THINKING`.
- [ ] Live waveform/pulse animation synced to mic & speaker RMS.
- [ ] System tray icon & startup toggle for hands-free daily use.

## Phase 4: Persistent Long-Term Memory — [COMPLETED]
- [x] Built local JSON storage (`src/memory/store.py` -> `memory/long_term_memory.json`) for facts, preferences, notes, and reminders.
- [x] Added `remember_fact`, `forget_fact`, `add_note`, `get_notes`, and `delete_note` tools to Gemini Live.
- [x] Auto-injected saved memory summary into the system prompt on every wake-up and ignored personal memory data in `.gitignore`.

## Phase 5: Desktop HUD / GUI & Polish — [UP NEXT]
- [ ] Build a sleek floating desktop orb/HUD (`src/gui/`) showing live states: `SLEEPING`, `LISTENING`, `SPEAKING`, `ACTION`.
- [ ] Live waveform/pulse animation synced to mic & speaker RMS.
- [ ] System tray icon & startup toggle for hands-free daily use.

## Phase 4: Persistent Long-Term Memory — [COMPLETED]
- [x] Built local JSON storage (`src/memory/store.py` -> `memory/long_term_memory.json`) for facts, preferences, notes, and reminders.
- [x] Added `remember_fact`, `forget_fact`, `add_note`, `get_notes`, and `delete_note` tools to Gemini Live.
- [x] Auto-injected saved memory summary into the system prompt on every wake-up and ignored personal memory data in `.gitignore`.

## Phase 4.5: Hybrid AI Brain (NVIDIA NIM Deep Brain) — [COMPLETED]
- [x] Integrated NVIDIA NIM API (`src/actions/deep_brain.py`) with `httpx` SSE streaming and reasoning-vs-content separation.
- [x] Added automatic 3-model fallback chains (`qwen/qwen4-35b-a3b`, `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3.5-lightning-30b-a3b`).
- [x] Split study explanations (`ask_deep_brain` -> `outputs/study/*.md`) from runnable code generation (`generate_code_file`).
- [x] Added `busy` lock in `_inactivity_watchdog`, honest `TOOL_FAILED:` reporting, and ask-first folder/filename confirmation before saving code.

## Phase 4.6: File & Folder Manager + Code Runner — [COMPLETED]
- [x] Built `src/actions/files.py` with OneDrive-aware Windows path resolution (`resolve_dir`).
- [x] Added `create_folder`, `list_files`, `move_files`, `rename_item`, and `run_code_file` tools.
- [x] Added last-saved-file tracking and multi-language execution (`.py`, `.java`, `.c`, `.cpp`, `.js`, `.html`/`.htm`).

## Phase 5: Desktop HUD / GUI & Polish — [UP NEXT]
- [ ] Build a sleek floating desktop orb/HUD (`src/gui/`) showing live states: `SLEEPING`, `LISTENING`, `SPEAKING`, `ACTION`.
- [ ] Live waveform/pulse animation synced to mic & speaker RMS.
- [ ] System tray icon & startup toggle for hands-free daily use.

## Phase 5: Desktop HUD / GUI & Daily-Driver Polish — [COMPLETED]
- [x] Installed `PySide6` and `qasync` and added them (along with `httpx`) to `requirements.txt`.
- [x] Built decoupled `JarvisEventBus` and live status/RMS hooks (`src/gui/events.py`, `audio.py`, `live_engine.py`, `deep_brain.py`).
- [x] Built draggable, holographic `QPainter` J.A.R.V.I.S. orb HUD (`src/gui/orb_window.py`) synced to real mic and speaker RMS with live status pill.
- [x] Integrated shared `qasync.QEventLoop` in `src/main.py` with `--cli` fallback and UTF-8 `logs/jarvis.log` redirection for `pythonw.exe`.
- [x] Added system tray icon (`src/gui/tray.py`), shared orb/tray right-click menu, and Windows Startup toggle (`src/gui/startup.py`).