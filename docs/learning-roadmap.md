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