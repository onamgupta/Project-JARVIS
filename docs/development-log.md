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

## Phase 4.5: Hybrid AI Brain — NVIDIA NIM Deep Brain (Dec 27, 2026)
### Built
- **Hybrid Architecture (`src/actions/deep_brain.py`):** Added NVIDIA NIM (`https://integrate.api.nvidia.com/v1/chat/completions`) as a heavy reasoning backend alongside Gemini Live so Gemini handles real-time voice, vision, and orchestration while NVIDIA handles deep study explanations and runnable code generation.
- **SSE Streaming & Thinking Separation:** Implemented `_stream_model()` using `httpx` Server-Sent Events (`stream=True`, `max_tokens=4096`, `max_total_seconds=75.0`, read timeout `30.0s`) to separate internal reasoning tokens (`reasoning_content`/`reasoning`) from final output (`content`), printing live `Thinking...` and `Writing...` progress in the terminal and saving only clean final answers.
- **Multi-Model Fallback Chains (`MODEL_CHAINS`):**
  - **Coding (`temperature=0.25`):** `qwen/qwen4-35b-a3b` -> `nvidia/nemotron-3.5-super-vl-120b-a12b` -> `nvidia/nemotron-3.5-lightning-30b-a3b`
  - **Study (`temperature=0.5`):** `nvidia/nemotron-3.5-super-vl-120b-a12b` -> `qwen/qwen4-35b-a3b` -> `nvidia/nemotron-3.5-lightning-30b-a3b`
- **Watchdog Busy Lock & Honest Failures (`src/core/live_engine.py`):** Added a `last_activity["busy"]` flag so the 15-second inactivity watchdog never disconnects during long tool calls, plus `TOOL_FAILED:` responses when API keys are missing or all models fail so Gemini reports errors honestly instead of claiming files were saved.
- **Dedicated Tools:**
  - `ask_deep_brain`: Saves formatted Markdown study notes to `outputs/study/study_<YYYYMMDD_HHMMSS>.md`, opens them in VS Code, and returns a 2–4 sentence spoken summary.
  - `generate_code_file`: Extracts the primary code block from model output, enforces matching `public class` names for `.java` files, saves runnable source files directly to a user-chosen folder and filename, opens them in VS Code, and tracks them as the last saved file.
- **Ask-First Coding Workflow:** Added system instruction and tool-description rules requiring JARVIS to ask for both the target folder/location and filename before calling `generate_code_file` if the user has not provided them yet.

### Issues Fixed
- **Missing Dependency:** Installed `httpx` in `.venv` (needed for NVIDIA API calls) and added it to `requirements.txt`.
- **Model Retirement (HTTP 410):** Replaced `qwen/qwen2.5-coder-32b-instruct` (end-of-life on May 12, 2026) after querying the live `/v1/models` endpoint to confirm active models.
- **Read Timeouts:** Migrated from non-streaming requests to SSE streaming because thinking models spent time generating internal reasoning before emitting final content.

---

## Phase 4.6: File & Folder Manager + Code Runner (Dec 27, 2026)
### Built
- **File Manager & Runner Module (`src/actions/files.py`):** Added 5 Gemini Live tools (`create_folder`, `list_files`, `move_files`, `rename_item`, `run_code_file`) and wired `FILES_DECLARATIONS` into `ALL_TOOLS` in `src/core/live_engine.py`.
- **OneDrive-Aware Path Resolution (`resolve_dir`):** Maps friendly Windows names (`desktop`, `documents`, `downloads`, `pictures`, `jarvis`, `project`) to real local folders, automatically detecting `OneDrive\Desktop` and `OneDrive\Documents` when present, plus nested relative and absolute paths.
- **Safe Batch File Operations:** Supports creating nested directories, listing up to 40 sorted items (`[DIR]` first), moving comma-separated filenames, wildcards (`*.pdf`, `*.png`), or all files (`all`, `everything`, `sab`, `all files`) with deduplication and collision skipping, and case-insensitive renaming.
- **Multi-Language Code Execution (`run_code_file`):** Tracks the most recently saved/generated file (`set_last_file`/`get_last_file`) so "run it" executes immediately. Launches `.py` (via active `sys.executable`), `.java` (`javac` + `java`), `.c` (`gcc`), `.cpp` (`g++`), and `.js` (`node`) in a new visible PowerShell window (`-NoExit`), and opens `.html`/`.htm` files in the default browser.
- **Output Cleanup:** Moved study notes exclusively to `outputs/study/` and replaced `.md` code dumps with direct runnable source files in user-selected folders.

## Phase 5: Floating Holographic Desktop HUD, System Tray & Silent Launch (Dec 28, 2026)
### Built
- **Thread-Safe Event Bridge (`src/gui/events.py`):** Added `JarvisState` (`SLEEPING`, `LISTENING`, `SPEAKING`, `ACTION`, `ERROR`), `JarvisEvent`, `JarvisEventBus` (with `emit()` and throttled `emit_level()` at `min_interval=0.04`), `normalize_rms()`, and `format_action_status()` to decouple core voice/tool threads from Qt widgets.
- **Live Pipeline Hooks (`src/actions/deep_brain.py`, `src/core/live_engine.py`, `src/core/audio.py`):**
  - Added optional `on_status` callbacks in `deep_brain.py` to stream live captions (`Thinking (<model>)...`, `Retrying backup model...`, `Writing study notes...`, `Writing <filename>...`).
  - Wired `JarvisEventBus` into `JarvisLiveEngine` for state transitions (`LISTENING`, `Hearing you...`, `SPEAKING`, `ACTION`, `ERROR` with 2.5s hold on `TOOL_FAILED:`/capture errors, `SLEEPING`).
  - Added smooth post-playback RMS decay and optional `on_speaker_rms` callback in `AudioIO.speaker_loop()` so the HUD meter pulses with real JARVIS speech.
- **Holographic J.A.R.V.I.S. HUD (`src/gui/orb_window.py`):** Built a frameless, translucent, always-on-top, draggable `264×294` `QWidget` rendered at ~60 FPS (`16ms` `QTimer`) using layered `QPainter` vector graphics (outer glowing arcs with dot/square pips, mid ring with hollow capsule arrays and 14-bar left audio/scan meter, 72-tick compass ring, inner glowing core ring, centered `J.A.R.V.I.S` text, and a fade-out status pill during idle `SLEEPING`). Marshals background events safely onto the GUI thread via `_EventBridge` (`Signal(object)`), plus `set_context_menu_handler()` / `contextMenuEvent()` for right-click menu access directly on the orb.
- **System Tray & Context Menu (`src/gui/tray.py`):** Added `JarvisTrayIcon` (`QSystemTrayIcon`) with in-memory 64×64 holographic state-colored icons (`build_jarvis_icon()`), always-on-top `QMenu` (`popup_menu()` shared with orb right-click), live status readout, Hide/Show Orb (plus tray double-click toggle), Reset Orb Position, Start with Windows toggle, Open Study Notes, Open Project Folder, and clean Quit JARVIS.
- **Windows Auto-Start (`src/gui/startup.py`):** Implemented `Project-JARVIS.lnk` creation/removal in the Windows Startup folder (`WScript.Shell`) targeting `.venv\Scripts\pythonw.exe` with `WorkingDirectory` set to the project root for silent boot launch without a terminal window.
- **`qasync` Entry Point & Windowless Logging (`src/main.py`):** Integrated `QApplication` (`setQuitOnLastWindowClosed(False)`) with `JarvisLiveEngine` and `WakeWordListener` on a shared `qasync.QEventLoop`, added `os.chdir(PROJECT_ROOT)` + `load_dotenv(PROJECT_ROOT / ".env")`, redirected `None` stdout/stderr to UTF-8 `logs/jarvis.log` under `pythonw.exe`, added a `200ms` SIGINT polling timer for reliable `Ctrl+C` shutdown, and kept `--cli` for headless terminal debugging.

### Issues Fixed
- **Direct Orb Right-Click Menu:** Wired `contextMenuEvent` on `JarvisOrbWindow` to `JarvisTrayIcon.popup_menu()` with `WindowStaysOnTopHint` so the menu opens above the always-on-top orb rather than only from the taskbar overflow tray icon.
- **Smooth Speaker Meter Decay:** Replaced idle sine-wave fallback during `SPEAKING` with real `speaker_rms` decay so bars drop naturally between syllables and after playback ends.
- **Path & Stdio Safety Under `pythonw.exe`:** Normalized working directory and added `logs/jarvis.log` redirection so silent startup/desktop shortcut launches keep `.env`, `memory/`, and `outputs/` working without crashing on missing console streams.