# Project JARVIS — Development Log

## Phase 1: Foundation & Live Text-to-Text Prototype (Dec 2026)
- Initialized `Project-JARVIS` repository with Python `.venv` (3.12.10), `.env` secret management, and `.gitignore`.
- Set up modular folder architecture: `src/core/`, `src/actions/`, `src/memory/`, `src/gui/`, and `docs/`.
- Built and tested an `asyncio`-based **text-to-text real-time chat** prototype using the **Gemini Live API** (`google-genai` SDK) over WebSockets before moving to audio.
---

## Phase 2: Real-Time Voice Loop, WASAPI Fix & Wake Word (Dec 26, 2026)
### Built
- **Live Voice Engine (`src/core/live_engine.py`, `src/core/config.py`):** Integrated `gemini-live-1` (`v1beta`) with real-time bidirectional PCM audio (`16kHz` mic in, `24kHz` speaker out), live transcripts, Hindi + English support, and female voice (`Kore`).
- **WASAPI Audio Pipeline (`src/core/audio.py`):** Locked mic capture to Windows WASAPI at native `48000 Hz` and converted audio cleanly to `16kHz` mono PCM using `scipy.signal.resample_poly`.
- **Zero-Quota Wake Word (`src/core/wake_word.py`):** Implemented offline-quota wake detection (`"Jarvis"` / `"Hey Jarvis"`) using free Google STT (`SpeechRecognition`) with adaptive noise floor (`0.0035`), top-5 alternatives, and non-blocking background checks.
- **Continuous Multi-Turn & Auto-Sleep:** Built an adaptive speech gate (0.5s pre-roll, 1.0s hang-time, digital silence while JARVIS speaks) plus a 15-second inactivity watchdog that sleeps and resumes with the last 10 turns of context.

### Key Bugs Solved
- **MME Driver Static/Buffer Glitch:** Default Windows MME input corrupted Intel Smart Sound mic audio. Fixed permanently by switching to WASAPI + native sample rate + `resample_poly`.
- **Turn-1 VAD Lock-Out:** Ambient mic noise after playback tricked Gemini's server-side VAD into thinking speech never ended. Fixed with digital-zero gating during silence/playback.

---

## Phase 3: Desktop Automation, Shortcuts & Screen Vision (Dec 27, 2026)
### Built
- **Function Calling Pipeline (`src/core/live_engine.py`):** Wired `DESKTOP_TOOLS` into `LiveConnectConfig` and handled live `tool_call` / `send_tool_response` events inside `_receive_loop`.
- **Desktop & System Controls (`src/actions/desktop.py`):**
  - App launcher (`open_app`), website launcher (`open_website`), and Google/YouTube search (`search_web`).
  - Native Windows `ctypes` media/volume keys (`volume_up`, `volume_down`, `volume_mute`, `media_play_pause`, `media_next`, `media_prev`) and `lock_screen`.
  - Live system monitoring (`get_system_stats` via `psutil` for CPU, RAM, Battery), folder opener (`open_folder`), clipboard read/copy (`clipboard_action`), and live time (`get_current_time`).
  - Multi-step custom routines (`run_shortcut`): `coding_mode`, `gaming_mode`, `study_mode`.
- **Live Screen Vision (`src/actions/vision.py`):** Added `capture_screen_jpeg()` using `Pillow` (`ImageGrab`) and wired `look_at_screen` to stream live compressed screenshots directly into Gemini Live's vision input.
- **Dependencies Updated:** Added `pillow` and `psutil` to `requirements.txt`.

---

## Phase 4: Persistent Long-Term Memory (Dec 27, 2026)
### Built
- **Local Memory Store (`src/memory/store.py`):** Built a zero-dependency JSON persistence layer (`memory/long_term_memory.json`) using Python's built-in `json` and `pathlib`.
- **Memory Tools:** Added 5 Gemini Live function tools — `remember_fact`, `forget_fact`, `add_note`, `get_notes`, and `delete_note` — with partial-match fallback for forgetting/deleting items.
- **Auto-Recall on Wake (`src/core/live_engine.py`):** Combined `DESKTOP_TOOLS` and `MEMORY_DECLARATIONS` into `ALL_TOOLS`, routed memory tool calls to `execute_memory_tool`, and injected `get_memory_summary()` into the system instruction so JARVIS remembers facts, preferences, and notes across restarts.
- **Privacy Protection:** Added `memory/long_term_memory.json` to `.gitignore` so personal notes and facts stay local and never get pushed to GitHub.
