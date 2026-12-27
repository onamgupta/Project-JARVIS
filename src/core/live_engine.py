import asyncio
from collections import deque
import time
import numpy as np
from google import genai
from google.genai import types
from actions.deep_brain import (
    DEEP_BRAIN_DECLARATIONS,
    DEEP_BRAIN_TOOL_NAMES,
    execute_deep_brain_tool,
)
from actions.desktop import DESKTOP_TOOLS, execute_tool
from actions.files import (
    FILES_DECLARATIONS,
    FILES_TOOL_NAMES,
    execute_files_tool,
)
from actions.vision import capture_screen_jpeg
from core.audio import AudioIO, compute_rms
from core.config import (
    API_VERSION,
    BASE_SYSTEM_INSTRUCTION,
    INPUT_SAMPLE_RATE,
    MODEL_NAME,
    SILENCE_SLEEP_SECONDS,
    VOICE_NAME,
)
from gui.events import JarvisEventBus, JarvisState, format_action_status
from memory.store import (
    MEMORY_DECLARATIONS,
    MEMORY_TOOL_NAMES,
    execute_memory_tool,
    get_memory_summary,
)

PRE_ROLL_CHUNKS = 5      # 0.5s pre-roll so the first word isn't clipped
SPEECH_HANG_CHUNKS = 10  # 1.0s post-speech tail before returning to clean silence

ALL_TOOLS = [
    types.Tool(
        function_declarations=(
            list(DESKTOP_TOOLS[0].function_declarations)
            + MEMORY_DECLARATIONS
            + DEEP_BRAIN_DECLARATIONS
            + FILES_DECLARATIONS
        )
    )
]


class JarvisLiveEngine:
    """Manages continuous multi-turn Gemini Live voice sessions with vision, tools, files, memory & deep brain."""

    def __init__(self, api_key: str, events: JarvisEventBus | None = None) -> None:
        self.client = genai.Client(
            api_key=api_key,
            http_options={"api_version": API_VERSION},
        )
        self.audio = AudioIO()
        self.events = events or JarvisEventBus()
        self.recent_context: list[str] = []

    def _build_instruction(self) -> str:
        tool_note = (
            "You have desktop tools to see the user's screen (look_at_screen), open apps/folders, "
            "open websites, search Google/YouTube, control volume/media/lock screen, check battery/CPU/RAM, "
            "read/copy the clipboard, run shortcuts (coding_mode, gaming_mode, study_mode), and check the time. "
            "You have long-term memory tools (remember_fact, forget_fact, add_note, get_notes, delete_note). "
            "You have file management and runner tools (create_folder, list_files, move_files, rename_item, run_code_file). "
            "You have NVIDIA deep brain tools: ask_deep_brain (for detailed study explanations saved to outputs/study/) "
            "and generate_code_file (for writing actual runnable code files).\n"
            "IMPORTANT CODING WORKFLOW: When the user asks you to write/create code, if they have NOT already specified "
            "both the folder/location AND filename, do NOT call generate_code_file yet — ask briefly in one sentence "
            "which folder (e.g. Desktop/folder name) and filename to save it in. Once they answer, call generate_code_file. "
            "When the user says 'run it' or 'isse run karo', call run_code_file immediately (leave filename empty for the last saved file)."
        )
        parts = [BASE_SYSTEM_INSTRUCTION, tool_note]

        saved_memory = get_memory_summary()
        if saved_memory:
            parts.append(f"Your persistent long-term memory:\n{saved_memory}")

        if self.recent_context:
            history = "\n".join(self.recent_context[-10:])
            parts.append(
                f"Recent conversation before you went to sleep (continue seamlessly from here):\n{history}"
            )

        return "\n\n".join(parts)

    async def run_awake_session(self) -> None:
        self.audio.reset()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=VOICE_NAME
                    )
                )
            ),
            tools=ALL_TOOLS,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            system_instruction=self._build_instruction(),
        )

        loop = asyncio.get_running_loop()
        mic_queue: asyncio.Queue[bytes] = asyncio.Queue()
        speaker_queue: asyncio.Queue[bytes] = asyncio.Queue()
        last_activity = {"time": time.monotonic(), "busy": False, "error_until": 0.0}

        async with self.client.aio.live.connect(model=MODEL_NAME, config=config) as session:
            print("[AWAKE] Connected! Listening...")
            self.events.emit(JarvisState.LISTENING, "Listening...", level=0.0)

            mic_stream = self.audio.start_mic(loop, mic_queue)

            wake_prompt = (
                "The user just woke you up again by saying Jarvis to continue the conversation. "
                "Reply in 1-3 words only, such as 'Yes?' or 'Listening.'"
                if self.recent_context
                else "The user just called you by saying Jarvis. "
                "Reply in 1-3 words only, such as 'Yes sir?' or 'Listening.'"
            )
            await session.send_realtime_input(text=wake_prompt)

            mic_task = asyncio.create_task(
                self._mic_loop(session, mic_queue, speaker_queue, last_activity)
            )
            def _on_speaker_rms(rms: float) -> None:
                if not last_activity["busy"] and time.monotonic() >= last_activity["error_until"]:
                    if self.events.state != JarvisState.SPEAKING:
                        self.events.emit(JarvisState.SPEAKING, "Speaking...")
                    self.events.emit_level(rms, floor=0.004, ceiling=0.14)

            speaker_task = asyncio.create_task(
                self.audio.speaker_loop(speaker_queue, on_speaker_rms=_on_speaker_rms)
            )
            recv_task = asyncio.create_task(
                self._receive_loop(session, speaker_queue, last_activity)
            )
            watchdog_task = asyncio.create_task(
                self._inactivity_watchdog(speaker_queue, last_activity)
            )

            try:
                done, pending = await asyncio.wait(
                    {mic_task, speaker_task, recv_task, watchdog_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

                for task in done:
                    if task is not watchdog_task and not task.cancelled():
                        exc = task.exception()
                        if exc:
                            raise exc
            finally:
                mic_stream.stop()
                mic_stream.close()
                self.events.emit(JarvisState.SLEEPING, "Sleeping", level=0.0)

    async def _send_audio(self, session, payload: bytes) -> None:
        await session.send_realtime_input(
            audio=types.Blob(
                data=payload,
                mime_type=f"audio/pcm;rate={INPUT_SAMPLE_RATE}",
            )
        )

    async def _mic_loop(
        self,
        session,
        mic_queue: asyncio.Queue,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        """Stream speech cleanly to Gemini so server-side VAD works on every turn."""
        pre_roll: deque[bytes] = deque(maxlen=PRE_ROLL_CHUNKS)
        noise_history: deque[float] = deque(maxlen=30)
        in_speech = False
        hang_left = 0

        while True:
            chunk = await mic_queue.get()
            silence = b"\x00" * len(chunk)
            now = time.monotonic()

            if last_activity["busy"]:
                last_activity["time"] = now
                in_speech = False
                hang_left = 0
                pre_roll.clear()
                await self._send_audio(session, silence)
                continue

            if self.audio.is_jarvis_speaking or not speaker_queue.empty():
                last_activity["time"] = now
                in_speech = False
                hang_left = 0
                pre_roll.clear()
                if now >= last_activity["error_until"]:
                    if self.events.state != JarvisState.SPEAKING:
                        self.events.emit(JarvisState.SPEAKING, "Speaking...")
                    self.events.emit_level(self.audio.speaker_rms, floor=0.004, ceiling=0.14)
                await self._send_audio(session, silence)
                continue

            if now >= last_activity["error_until"] and self.events.state != JarvisState.LISTENING:
                self.events.emit(JarvisState.LISTENING, "Listening...", level=0.0)

            rms = compute_rms(chunk)

            if len(noise_history) < 5:
                noise_history.append(rms)
                pre_roll.append(chunk)
                await self._send_audio(session, silence)
                continue

            noise_floor = float(np.percentile(list(noise_history), 25))
            speech_threshold = max(0.0035, noise_floor * 2.2)
            viz_floor = max(0.002, noise_floor * 1.3)

            if rms >= speech_threshold:
                last_activity["time"] = now
                hang_left = SPEECH_HANG_CHUNKS
                if not in_speech:
                    in_speech = True
                    if now >= last_activity["error_until"]:
                        self.events.emit(JarvisState.LISTENING, "Hearing you...")
                    for old_chunk in pre_roll:
                        await self._send_audio(session, old_chunk)
                    pre_roll.clear()
                if now >= last_activity["error_until"]:
                    self.events.emit_level(rms, floor=viz_floor)
                await self._send_audio(session, chunk)
            elif in_speech:
                last_activity["time"] = now
                hang_left -= 1
                if now >= last_activity["error_until"]:
                    self.events.emit_level(rms, floor=viz_floor)
                await self._send_audio(session, chunk)
                if hang_left <= 0:
                    in_speech = False
                    if now >= last_activity["error_until"]:
                        self.events.emit(JarvisState.LISTENING, "Listening...", level=0.0)
                    await self._send_audio(session, silence)
            else:
                noise_history.append(rms)
                pre_roll.append(chunk)
                if now >= last_activity["error_until"]:
                    self.events.emit_level(rms, floor=viz_floor)
                await self._send_audio(session, silence)

    async def _receive_loop(
        self,
        session,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        user_buf = ""
        jarvis_buf = ""
        printing_jarvis = False

        while True:
            got_message = False
            async for response in session.receive():
                got_message = True

                if response.tool_call:
                    last_activity["busy"] = True
                    last_activity["time"] = time.monotonic()
                    try:
                        if user_buf.strip():
                            print(f"\nYou: {user_buf.strip()}")
                            self.recent_context.append(f"User: {user_buf.strip()}")
                            user_buf = ""

                        function_responses = []
                        for fc in response.tool_call.function_calls:
                            args = dict(fc.args) if fc.args else {}
                            print(f"  [Action]: {fc.name}({args})")
                            self.events.emit(
                                JarvisState.ACTION,
                                format_action_status(fc.name, args),
                                level=0.0,
                                detail=fc.name,
                            )

                            if fc.name == "look_at_screen":
                                try:
                                    jpeg_bytes = await asyncio.to_thread(capture_screen_jpeg)
                                    await session.send_realtime_input(
                                        video=types.Blob(
                                            data=jpeg_bytes,
                                            mime_type="image/jpeg",
                                        )
                                    )
                                    result = (
                                        "Live screenshot sent to your vision input. "
                                        "Describe or answer based on what you see on the screen."
                                    )
                                except Exception as exc:
                                    result = f"Failed to capture screen: {exc}"
                                    self.events.emit(
                                        JarvisState.ERROR,
                                        "Screen capture failed",
                                        level=0.0,
                                        detail=fc.name,
                                    )
                                    last_activity["error_until"] = time.monotonic() + 2.5
                            elif fc.name in MEMORY_TOOL_NAMES:
                                result = await asyncio.to_thread(execute_memory_tool, fc.name, args)
                            elif fc.name in DEEP_BRAIN_TOOL_NAMES:
                                on_status = lambda text, tool=fc.name: self.events.emit(
                                    JarvisState.ACTION, text, detail=tool
                                )
                                result = await asyncio.to_thread(
                                    execute_deep_brain_tool, fc.name, args, on_status
                                )
                            elif fc.name in FILES_TOOL_NAMES:
                                result = await asyncio.to_thread(execute_files_tool, fc.name, args)
                            else:
                                result = await asyncio.to_thread(execute_tool, fc.name, args)

                            if isinstance(result, str) and result.startswith("TOOL_FAILED:"):
                                self.events.emit(
                                    JarvisState.ERROR,
                                    "Action failed",
                                    level=0.0,
                                    detail=fc.name,
                                )
                                last_activity["error_until"] = time.monotonic() + 2.5

                            function_responses.append(
                                types.FunctionResponse(
                                    id=fc.id,
                                    name=fc.name,
                                    response={"result": result},
                                )
                            )
                        await session.send_tool_response(function_responses=function_responses)
                    finally:
                        last_activity["busy"] = False
                        last_activity["time"] = time.monotonic()
                    continue

                sc = response.server_content
                if not sc:
                    continue

                if sc.input_transcription and sc.input_transcription.text:
                    last_activity["time"] = time.monotonic()
                    user_buf += sc.input_transcription.text

                if sc.model_turn:
                    last_activity["time"] = time.monotonic()
                    if user_buf.strip() and not printing_jarvis:
                        print(f"\nYou: {user_buf.strip()}")
                        self.recent_context.append(f"User: {user_buf.strip()}")
                        user_buf = ""
                    for part in sc.model_turn.parts:
                        if part.inline_data and part.inline_data.data:
                            await speaker_queue.put(part.inline_data.data)

                if sc.output_transcription and sc.output_transcription.text:
                    last_activity["time"] = time.monotonic()
                    if not printing_jarvis:
                        if user_buf.strip():
                            print(f"\nYou: {user_buf.strip()}")
                            self.recent_context.append(f"User: {user_buf.strip()}")
                            user_buf = ""
                        print("JARVIS: ", end="", flush=True)
                        printing_jarvis = True
                    text = sc.output_transcription.text
                    print(text, end="", flush=True)
                    jarvis_buf += text

                if sc.turn_complete:
                    if printing_jarvis:
                        print()
                        printing_jarvis = False
                    if user_buf.strip():
                        self.recent_context.append(f"User: {user_buf.strip()}")
                        user_buf = ""
                    if jarvis_buf.strip():
                        self.recent_context.append(f"JARVIS: {jarvis_buf.strip()}")
                        jarvis_buf = ""
                    last_activity["time"] = time.monotonic()

            if not got_message:
                break

    async def _inactivity_watchdog(
        self,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        while True:
            await asyncio.sleep(0.5)
            if self.audio.is_jarvis_speaking or not speaker_queue.empty() or last_activity["busy"]:
                last_activity["time"] = time.monotonic()
                continue
            idle = time.monotonic() - last_activity["time"]
            if idle >= SILENCE_SLEEP_SECONDS:
                return
'''import asyncio
from collections import deque
import time
import numpy as np
from google import genai
from google.genai import types
from actions.deep_brain import (
    DEEP_BRAIN_DECLARATIONS,
    DEEP_BRAIN_TOOL_NAMES,
    execute_deep_brain_tool,
)
from actions.desktop import DESKTOP_TOOLS, execute_tool
from actions.files import (
    FILES_DECLARATIONS,
    FILES_TOOL_NAMES,
    execute_files_tool,
)
from actions.vision import capture_screen_jpeg
from core.audio import AudioIO, compute_rms
from core.config import (
    API_VERSION,
    BASE_SYSTEM_INSTRUCTION,
    INPUT_SAMPLE_RATE,
    MODEL_NAME,
    SILENCE_SLEEP_SECONDS,
    VOICE_NAME,
)
from memory.store import (
    MEMORY_DECLARATIONS,
    MEMORY_TOOL_NAMES,
    execute_memory_tool,
    get_memory_summary,
)

PRE_ROLL_CHUNKS = 5      # 0.5s pre-roll so the first word isn't clipped
SPEECH_HANG_CHUNKS = 10  # 1.0s post-speech tail before returning to clean silence

ALL_TOOLS = [
    types.Tool(
        function_declarations=(
            list(DESKTOP_TOOLS[0].function_declarations)
            + MEMORY_DECLARATIONS
            + DEEP_BRAIN_DECLARATIONS
            + FILES_DECLARATIONS
        )
    )
]


class JarvisLiveEngine:
    """Manages continuous multi-turn Gemini Live voice sessions with vision, tools, files, memory & deep brain."""

    def __init__(self, api_key: str) -> None:
        self.client = genai.Client(
            api_key=api_key,
            http_options={"api_version": API_VERSION},
        )
        self.audio = AudioIO()
        self.recent_context: list[str] = []

    def _build_instruction(self) -> str:
        tool_note = (
            "You have desktop tools to see the user's screen (look_at_screen), open apps/folders, "
            "open websites, search Google/YouTube, control volume/media/lock screen, check battery/CPU/RAM, "
            "read/copy the clipboard, run shortcuts (coding_mode, gaming_mode, study_mode), and check the time. "
            "You have long-term memory tools (remember_fact, forget_fact, add_note, get_notes, delete_note). "
            "You have file management and runner tools (create_folder, list_files, move_files, rename_item, run_code_file). "
            "You have NVIDIA deep brain tools: ask_deep_brain (for detailed study explanations saved to outputs/study/) "
            "and generate_code_file (for writing actual runnable code files).\n"
            "IMPORTANT CODING WORKFLOW: When the user asks you to write/create code, if they have NOT already specified "
            "both the folder/location AND filename, do NOT call generate_code_file yet — ask briefly in one sentence "
            "which folder (e.g. Desktop/folder name) and filename to save it in. Once they answer, call generate_code_file. "
            "When the user says 'run it' or 'isse run karo', call run_code_file immediately (leave filename empty for the last saved file)."
        )
        parts = [BASE_SYSTEM_INSTRUCTION, tool_note]

        saved_memory = get_memory_summary()
        if saved_memory:
            parts.append(f"Your persistent long-term memory:\n{saved_memory}")

        if self.recent_context:
            history = "\n".join(self.recent_context[-10:])
            parts.append(
                f"Recent conversation before you went to sleep (continue seamlessly from here):\n{history}"
            )

        return "\n\n".join(parts)

    async def run_awake_session(self) -> None:
        self.audio.reset()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=VOICE_NAME
                    )
                )
            ),
            tools=ALL_TOOLS,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            system_instruction=self._build_instruction(),
        )

        loop = asyncio.get_running_loop()
        mic_queue: asyncio.Queue[bytes] = asyncio.Queue()
        speaker_queue: asyncio.Queue[bytes] = asyncio.Queue()
        last_activity = {"time": time.monotonic(), "busy": False}

        async with self.client.aio.live.connect(model=MODEL_NAME, config=config) as session:
            print("[AWAKE] Connected! Listening...")

            mic_stream = self.audio.start_mic(loop, mic_queue)

            wake_prompt = (
                "The user just woke you up again by saying Jarvis to continue the conversation. "
                "Reply in 1-3 words only, such as 'Yes?' or 'Listening.'"
                if self.recent_context
                else "The user just called you by saying Jarvis. "
                "Reply in 1-3 words only, such as 'Yes sir?' or 'Listening.'"
            )
            await session.send_realtime_input(text=wake_prompt)

            mic_task = asyncio.create_task(
                self._mic_loop(session, mic_queue, speaker_queue, last_activity)
            )
            speaker_task = asyncio.create_task(
                self.audio.speaker_loop(speaker_queue)
            )
            recv_task = asyncio.create_task(
                self._receive_loop(session, speaker_queue, last_activity)
            )
            watchdog_task = asyncio.create_task(
                self._inactivity_watchdog(speaker_queue, last_activity)
            )

            try:
                done, pending = await asyncio.wait(
                    {mic_task, speaker_task, recv_task, watchdog_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

                for task in done:
                    if task is not watchdog_task and not task.cancelled():
                        exc = task.exception()
                        if exc:
                            raise exc
            finally:
                mic_stream.stop()
                mic_stream.close()

    async def _send_audio(self, session, payload: bytes) -> None:
        await session.send_realtime_input(
            audio=types.Blob(
                data=payload,
                mime_type=f"audio/pcm;rate={INPUT_SAMPLE_RATE}",
            )
        )

    async def _mic_loop(
        self,
        session,
        mic_queue: asyncio.Queue,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        """Stream speech cleanly to Gemini so server-side VAD works on every turn."""
        pre_roll: deque[bytes] = deque(maxlen=PRE_ROLL_CHUNKS)
        noise_history: deque[float] = deque(maxlen=30)
        in_speech = False
        hang_left = 0

        while True:
            chunk = await mic_queue.get()
            silence = b"\x00" * len(chunk)

            if self.audio.is_jarvis_speaking or not speaker_queue.empty() or last_activity["busy"]:
                last_activity["time"] = time.monotonic()
                in_speech = False
                hang_left = 0
                pre_roll.clear()
                await self._send_audio(session, silence)
                continue

            rms = compute_rms(chunk)

            if len(noise_history) < 5:
                noise_history.append(rms)
                pre_roll.append(chunk)
                await self._send_audio(session, silence)
                continue

            noise_floor = float(np.percentile(list(noise_history), 25))
            speech_threshold = max(0.0035, noise_floor * 2.2)

            if rms >= speech_threshold:
                last_activity["time"] = time.monotonic()
                hang_left = SPEECH_HANG_CHUNKS
                if not in_speech:
                    in_speech = True
                    for old_chunk in pre_roll:
                        await self._send_audio(session, old_chunk)
                    pre_roll.clear()
                await self._send_audio(session, chunk)
            elif in_speech:
                last_activity["time"] = time.monotonic()
                hang_left -= 1
                await self._send_audio(session, chunk)
                if hang_left <= 0:
                    in_speech = False
                    await self._send_audio(session, silence)
            else:
                noise_history.append(rms)
                pre_roll.append(chunk)
                await self._send_audio(session, silence)

    async def _receive_loop(
        self,
        session,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        user_buf = ""
        jarvis_buf = ""
        printing_jarvis = False

        while True:
            got_message = False
            async for response in session.receive():
                got_message = True

                if response.tool_call:
                    last_activity["busy"] = True
                    last_activity["time"] = time.monotonic()
                    try:
                        if user_buf.strip():
                            print(f"\nYou: {user_buf.strip()}")
                            self.recent_context.append(f"User: {user_buf.strip()}")
                            user_buf = ""

                        function_responses = []
                        for fc in response.tool_call.function_calls:
                            args = dict(fc.args) if fc.args else {}
                            print(f"  [Action]: {fc.name}({args})")

                            if fc.name == "look_at_screen":
                                try:
                                    jpeg_bytes = await asyncio.to_thread(capture_screen_jpeg)
                                    await session.send_realtime_input(
                                        video=types.Blob(
                                            data=jpeg_bytes,
                                            mime_type="image/jpeg",
                                        )
                                    )
                                    result = (
                                        "Live screenshot sent to your vision input. "
                                        "Describe or answer based on what you see on the screen."
                                    )
                                except Exception as exc:
                                    result = f"Failed to capture screen: {exc}"
                            elif fc.name in MEMORY_TOOL_NAMES:
                                result = await asyncio.to_thread(execute_memory_tool, fc.name, args)
                            elif fc.name in DEEP_BRAIN_TOOL_NAMES:
                                result = await asyncio.to_thread(execute_deep_brain_tool, fc.name, args)
                            elif fc.name in FILES_TOOL_NAMES:
                                result = await asyncio.to_thread(execute_files_tool, fc.name, args)
                            else:
                                result = await asyncio.to_thread(execute_tool, fc.name, args)

                            function_responses.append(
                                types.FunctionResponse(
                                    id=fc.id,
                                    name=fc.name,
                                    response={"result": result},
                                )
                            )
                        await session.send_tool_response(function_responses=function_responses)
                    finally:
                        last_activity["busy"] = False
                        last_activity["time"] = time.monotonic()
                    continue

                sc = response.server_content
                if not sc:
                    continue

                if sc.input_transcription and sc.input_transcription.text:
                    last_activity["time"] = time.monotonic()
                    user_buf += sc.input_transcription.text

                if sc.model_turn:
                    last_activity["time"] = time.monotonic()
                    if user_buf.strip() and not printing_jarvis:
                        print(f"\nYou: {user_buf.strip()}")
                        self.recent_context.append(f"User: {user_buf.strip()}")
                        user_buf = ""
                    for part in sc.model_turn.parts:
                        if part.inline_data and part.inline_data.data:
                            await speaker_queue.put(part.inline_data.data)

                if sc.output_transcription and sc.output_transcription.text:
                    last_activity["time"] = time.monotonic()
                    if not printing_jarvis:
                        if user_buf.strip():
                            print(f"\nYou: {user_buf.strip()}")
                            self.recent_context.append(f"User: {user_buf.strip()}")
                            user_buf = ""
                        print("JARVIS: ", end="", flush=True)
                        printing_jarvis = True
                    text = sc.output_transcription.text
                    print(text, end="", flush=True)
                    jarvis_buf += text

                if sc.turn_complete:
                    if printing_jarvis:
                        print()
                        printing_jarvis = False
                    if user_buf.strip():
                        self.recent_context.append(f"User: {user_buf.strip()}")
                        user_buf = ""
                    if jarvis_buf.strip():
                        self.recent_context.append(f"JARVIS: {jarvis_buf.strip()}")
                        jarvis_buf = ""
                    last_activity["time"] = time.monotonic()

            if not got_message:
                break

    async def _inactivity_watchdog(
        self,
        speaker_queue: asyncio.Queue,
        last_activity: dict,
    ) -> None:
        while True:
            await asyncio.sleep(0.5)
            if self.audio.is_jarvis_speaking or not speaker_queue.empty() or last_activity["busy"]:
                last_activity["time"] = time.monotonic()
                continue
            idle = time.monotonic() - last_activity["time"]
            if idle >= SILENCE_SLEEP_SECONDS:
                return
'''