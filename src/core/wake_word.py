import asyncio
from collections import deque
from math import gcd
import msvcrt
import queue
import numpy as np
from scipy.signal import resample_poly
import sounddevice as sd
import speech_recognition as sr
from core.audio import get_clean_mic_config
from core.config import INPUT_SAMPLE_RATE

WAKE_TRIGGERS = (
    "jarvis",
    "jervis",
    "jar vis",
    "charvis",
    "darvis",
    "garvis",
    "travis",
    "service",
    "hey jar",
)


def _rms_f32(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    s = samples - np.mean(samples)
    return float(np.sqrt(np.mean(s * s)))


def _prepare_16k_pcm(raw_float_clip: np.ndarray, native_sr: int) -> tuple[bytes, int]:
    """Resample the full clip cleanly once to 16kHz and normalize for Google STT."""
    clip = raw_float_clip.astype(np.float32)
    clip -= np.mean(clip)
    if native_sr != INPUT_SAMPLE_RATE:
        g = gcd(INPUT_SAMPLE_RATE, native_sr)
        clip = resample_poly(clip, INPUT_SAMPLE_RATE // g, native_sr // g)

    peak = float(np.max(np.abs(clip)))
    peak_int16 = int(min(32767, peak * 32767.0))
    if peak > 0.005:
        gain = min(12.0, 0.75 / peak)
        clip = clip * gain

    pcm = np.clip(clip * 32767.0, -32768, 32767).astype(np.int16).tobytes()
    return pcm, peak_int16


class WakeWordListener:
    """Listens for 'Jarvis' or 'Hey Jarvis' using clean WASAPI audio + free Google STT."""

    def __init__(self) -> None:
        self.recognizer = sr.Recognizer()
        self.recognizer.operation_timeout = 5

    def _recognize_clip(self, raw_float_clip: np.ndarray, native_sr: int) -> tuple[list[str], str, int]:
        pcm_16k, peak = _prepare_16k_pcm(raw_float_clip, native_sr)
        if peak < 150:
            return [], "too_quiet", peak
        audio = sr.AudioData(pcm_16k, INPUT_SAMPLE_RATE, 2)
        try:
            result = self.recognizer.recognize_google(
                audio, language="en-IN", show_all=True
            )
            if isinstance(result, dict) and result.get("alternative"):
                alts = [
                    a["transcript"].lower()
                    for a in result["alternative"]
                    if a.get("transcript")
                ]
                return alts, "", peak
            return [], "unclear", peak
        except Exception as exc:
            return [], str(exc), peak

    async def wait_for_wake_word(self) -> None:
        """Wait until 'Jarvis' / 'Hey Jarvis' is heard (or Enter is pressed)."""
        await asyncio.sleep(0.35)

        device_idx, native_sr, ch, mic_name = get_clean_mic_config()
        blocksize = int(native_sr * 0.1)  # 100ms chunks

        audio_q: queue.Queue[np.ndarray] = queue.Queue()
        pre_roll: deque[np.ndarray] = deque(maxlen=5)  # 0.5s pre-roll
        noise_history: deque[float] = deque(maxlen=25)
        wake_event = asyncio.Event()
        check_tasks: set[asyncio.Task] = set()

        def callback(indata, frames, time_info, status):
            mono = indata[:, 0].copy() if indata.ndim > 1 else indata.reshape(-1).copy()
            audio_q.put(mono)

        async def check_clip(raw_float_clip: np.ndarray) -> None:
            try:
                alts, err, peak = await asyncio.wait_for(
                    asyncio.to_thread(self._recognize_clip, raw_float_clip, native_sr),
                    timeout=5.5,
                )
            except asyncio.TimeoutError:
                print("\n  [Wake]: timeout (slow network)")
                return

            if wake_event.is_set():
                return

            if alts:
                print(f"\n  [Heard]: {alts[0]}")
                if any(trigger in alt for alt in alts for trigger in WAKE_TRIGGERS):
                    wake_event.set()
            elif err == "too_quiet":
                return
            else:
                print(f"\n  [Wake]: {err} (peak={peak})")

        print(f"  [Mic]: {mic_name} @ {native_sr}Hz")

        with sd.InputStream(
            device=device_idx,
            samplerate=native_sr,
            channels=ch,
            dtype="float32",
            blocksize=blocksize,
            callback=callback,
        ):
            while len(noise_history) < 5:
                try:
                    noise_history.append(_rms_f32(audio_q.get_nowait()))
                except queue.Empty:
                    await asyncio.sleep(0.02)

            tick = 0
            recording = False
            frames: list[np.ndarray] = []
            post_chunks = 0
            silent_chunks = 0

            try:
                while not wake_event.is_set():
                    if msvcrt.kbhit():
                        if msvcrt.getwch() in ("\r", "\n"):
                            print()
                            return

                    try:
                        chunk = audio_q.get_nowait()
                    except queue.Empty:
                        await asyncio.sleep(0.02)
                        continue

                    rms = _rms_f32(chunk)
                    noise_floor = float(np.percentile(list(noise_history), 25))
                    # Sensitive enough for clean 0.001 WASAPI mic
                    trigger_rms = max(0.0035, min(0.05, noise_floor * 2.5))

                    if not recording:
                        pre_roll.append(chunk)
                        if rms >= trigger_rms:
                            recording = True
                            frames = list(pre_roll)
                            post_chunks = 0
                            silent_chunks = 0
                            print(
                                "\r  [Listening...]                                          ",
                                end="",
                                flush=True,
                            )
                        else:
                            noise_history.append(rms)
                            tick += 1
                            if tick % 5 == 0:
                                print(
                                    f"\r  [Ready | Mic={rms:.4f}/{trigger_rms:.4f}] Say 'Jarvis'...   ",
                                    end="",
                                    flush=True,
                                )
                    else:
                        frames.append(chunk)
                        post_chunks += 1
                        if rms < trigger_rms * 0.75:
                            silent_chunks += 1
                        else:
                            silent_chunks = 0

                        if (post_chunks >= 8 and silent_chunks >= 5) or post_chunks >= 24:
                            full_clip = np.concatenate(frames)
                            recording = False
                            frames = []
                            pre_roll.clear()

                            if len(check_tasks) < 2:
                                task = asyncio.create_task(check_clip(full_clip))
                                check_tasks.add(task)
                                task.add_done_callback(check_tasks.discard)
            finally:
                for task in list(check_tasks):
                    task.cancel()