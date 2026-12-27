import asyncio
from collections.abc import Callable
from math import gcd
import time
import numpy as np
from scipy.signal import resample_poly
import sounddevice as sd
from core.config import (
    CHANNELS,
    ECHO_TAIL_SECONDS,
    INPUT_SAMPLE_RATE,
    MIC_CHUNK_SAMPLES,
    OUTPUT_SAMPLE_RATE,
    SPEAKER_SLICE_BYTES,
)


def get_clean_mic_config() -> tuple[int | None, int, int, str]:
    """Select Windows WASAPI mic with native sample rate & channels."""
    devices = sd.query_devices()
    wasapi_fallback = None
    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] <= 0:
            continue
        api_name = sd.query_hostapis(dev["hostapi"])["name"]
        if "WASAPI" in api_name:
            ch = min(int(dev["max_input_channels"]), 2)
            sr = int(dev["default_samplerate"])
            if "microphone" in dev["name"].lower():
                return idx, sr, ch, dev["name"]
            if wasapi_fallback is None:
                wasapi_fallback = (idx, sr, ch, dev["name"])

    if wasapi_fallback is not None:
        return wasapi_fallback

    default_dev = sd.query_devices(kind="input")
    return (
        None,
        int(default_dev["default_samplerate"]),
        min(int(default_dev["max_input_channels"]), 2),
        default_dev["name"],
    )


def to_native_mono_pcm(indata: np.ndarray) -> bytes:
    """Take channel 0 as clean 16-bit mono PCM at native sample rate (zero resampling)."""
    mono = indata[:, 0] if indata.ndim > 1 else indata.reshape(-1)
    return np.clip(mono * 32767.0, -32768, 32767).astype(np.int16).tobytes()


def to_16k_mono_pcm(indata: np.ndarray, native_sr: int) -> bytes:
    """Convert float32 native WASAPI mic audio to clean anti-aliased 16kHz 16-bit mono PCM."""
    mono = indata[:, 0] if indata.ndim > 1 else indata.reshape(-1)
    if native_sr != INPUT_SAMPLE_RATE:
        g = gcd(INPUT_SAMPLE_RATE, native_sr)
        mono = resample_poly(mono.astype(np.float32), INPUT_SAMPLE_RATE // g, native_sr // g)
    return np.clip(mono * 32767.0, -32768, 32767).astype(np.int16).tobytes()


def compute_rms(pcm_bytes: bytes) -> float:
    """Return DC-removed normalized RMS loudness (0.0 to 1.0) of 16-bit PCM audio."""
    if not pcm_bytes:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    samples -= np.mean(samples)
    return float(np.sqrt(np.mean(samples * samples)) + 1e-8)


def clear_queue(queue: asyncio.Queue) -> None:
    while not queue.empty():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            break


class AudioIO:
    """Manages clean WASAPI mic capture, low-latency speaker playback, and echo tracking."""

    def __init__(self) -> None:
        self._speaker_rms: float = 0.0
        self._speaking_until: float = 0.0
        self._last_slice_end: float = 0.0
        self._cancel_playback: bool = False

    def reset(self) -> None:
        self._speaker_rms = 0.0
        self._speaking_until = 0.0
        self._last_slice_end = 0.0
        self._cancel_playback = False

    @property
    def is_jarvis_speaking(self) -> bool:
        return time.monotonic() < self._speaking_until

    @property
    def speaker_rms(self) -> float:
        if not self.is_jarvis_speaking:
            return 0.0
        past_end = time.monotonic() - self._last_slice_end
        if past_end <= 0.0:
            return self._speaker_rms
        # Smoothly decay to zero during ECHO_TAIL_SECONDS after playback stops
        return self._speaker_rms * max(0.0, 1.0 - past_end / 0.22)

    def stop_playback_now(self, speaker_queue: asyncio.Queue) -> None:
        self._cancel_playback = True
        clear_queue(speaker_queue)
        self._speaker_rms = 0.0
        self._speaking_until = 0.0
        self._last_slice_end = 0.0

    def start_mic(self, loop: asyncio.AbstractEventLoop, mic_queue: asyncio.Queue):
        device_idx, native_sr, ch, _ = get_clean_mic_config()
        blocksize = int(native_sr * (MIC_CHUNK_SAMPLES / INPUT_SAMPLE_RATE))

        def callback(indata, frames, time_info, status):
            pcm = to_16k_mono_pcm(indata, native_sr)
            loop.call_soon_threadsafe(mic_queue.put_nowait, pcm)

        stream = sd.InputStream(
            device=device_idx,
            samplerate=native_sr,
            channels=ch,
            dtype="float32",
            blocksize=blocksize,
            callback=callback,
        )
        stream.start()
        return stream

    async def speaker_loop(
        self,
        speaker_queue: asyncio.Queue,
        on_speaker_rms: Callable[[float], None] | None = None,
    ) -> None:
        stream = sd.RawOutputStream(
            samplerate=OUTPUT_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
        )
        stream.start()
        try:
            while True:
                chunk = await speaker_queue.get()
                self._cancel_playback = False

                for i in range(0, len(chunk), SPEAKER_SLICE_BYTES):
                    if self._cancel_playback:
                        break
                    part = chunk[i : i + SPEAKER_SLICE_BYTES]
                    rms = max(self._speaker_rms * 0.65, compute_rms(part))
                    self._speaker_rms = rms
                    now = time.monotonic()
                    slice_dur = (len(part) / 2.0) / max(1, OUTPUT_SAMPLE_RATE * CHANNELS)
                    self._last_slice_end = now + slice_dur
                    self._speaking_until = now + ECHO_TAIL_SECONDS
                    if on_speaker_rms is not None:
                        on_speaker_rms(rms)
                    await asyncio.to_thread(stream.write, part)
        finally:
            stream.stop()
            stream.close()
'''import asyncio
from math import gcd
import time
import numpy as np
from scipy.signal import resample_poly
import sounddevice as sd
from core.config import (
    CHANNELS,
    ECHO_TAIL_SECONDS,
    INPUT_SAMPLE_RATE,
    MIC_CHUNK_SAMPLES,
    OUTPUT_SAMPLE_RATE,
    SPEAKER_SLICE_BYTES,
)


def get_clean_mic_config() -> tuple[int | None, int, int, str]:
    """Select Windows WASAPI mic with native sample rate & channels."""
    devices = sd.query_devices()
    wasapi_fallback = None
    for idx, dev in enumerate(devices):
        if dev["max_input_channels"] <= 0:
            continue
        api_name = sd.query_hostapis(dev["hostapi"])["name"]
        if "WASAPI" in api_name:
            ch = min(int(dev["max_input_channels"]), 2)
            sr = int(dev["default_samplerate"])
            if "microphone" in dev["name"].lower():
                return idx, sr, ch, dev["name"]
            if wasapi_fallback is None:
                wasapi_fallback = (idx, sr, ch, dev["name"])

    if wasapi_fallback is not None:
        return wasapi_fallback

    default_dev = sd.query_devices(kind="input")
    return (
        None,
        int(default_dev["default_samplerate"]),
        min(int(default_dev["max_input_channels"]), 2),
        default_dev["name"],
    )


def to_native_mono_pcm(indata: np.ndarray) -> bytes:
    """Take channel 0 as clean 16-bit mono PCM at native sample rate (zero resampling)."""
    mono = indata[:, 0] if indata.ndim > 1 else indata.reshape(-1)
    return np.clip(mono * 32767.0, -32768, 32767).astype(np.int16).tobytes()


def to_16k_mono_pcm(indata: np.ndarray, native_sr: int) -> bytes:
    """Convert float32 native WASAPI mic audio to clean anti-aliased 16kHz 16-bit mono PCM."""
    mono = indata[:, 0] if indata.ndim > 1 else indata.reshape(-1)
    if native_sr != INPUT_SAMPLE_RATE:
        g = gcd(INPUT_SAMPLE_RATE, native_sr)
        mono = resample_poly(mono.astype(np.float32), INPUT_SAMPLE_RATE // g, native_sr // g)
    return np.clip(mono * 32767.0, -32768, 32767).astype(np.int16).tobytes()


def compute_rms(pcm_bytes: bytes) -> float:
    """Return DC-removed normalized RMS loudness (0.0 to 1.0) of 16-bit PCM audio."""
    if not pcm_bytes:
        return 0.0
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    samples -= np.mean(samples)
    return float(np.sqrt(np.mean(samples * samples)) + 1e-8)


def clear_queue(queue: asyncio.Queue) -> None:
    while not queue.empty():
        try:
            queue.get_nowait()
        except asyncio.QueueEmpty:
            break


class AudioIO:
    """Manages clean WASAPI mic capture, low-latency speaker playback, and echo tracking."""

    def __init__(self) -> None:
        self._speaker_rms: float = 0.0
        self._speaking_until: float = 0.0
        self._cancel_playback: bool = False

    def reset(self) -> None:
        self._speaker_rms = 0.0
        self._speaking_until = 0.0
        self._cancel_playback = False

    @property
    def is_jarvis_speaking(self) -> bool:
        return time.monotonic() < self._speaking_until

    @property
    def speaker_rms(self) -> float:
        return self._speaker_rms if self.is_jarvis_speaking else 0.0

    def stop_playback_now(self, speaker_queue: asyncio.Queue) -> None:
        self._cancel_playback = True
        clear_queue(speaker_queue)
        self._speaker_rms = 0.0
        self._speaking_until = 0.0

    def start_mic(self, loop: asyncio.AbstractEventLoop, mic_queue: asyncio.Queue):
        device_idx, native_sr, ch, _ = get_clean_mic_config()
        blocksize = int(native_sr * (MIC_CHUNK_SAMPLES / INPUT_SAMPLE_RATE))

        def callback(indata, frames, time_info, status):
            pcm = to_16k_mono_pcm(indata, native_sr)
            loop.call_soon_threadsafe(mic_queue.put_nowait, pcm)

        stream = sd.InputStream(
            device=device_idx,
            samplerate=native_sr,
            channels=ch,
            dtype="float32",
            blocksize=blocksize,
            callback=callback,
        )
        stream.start()
        return stream

    async def speaker_loop(self, speaker_queue: asyncio.Queue) -> None:
        stream = sd.RawOutputStream(
            samplerate=OUTPUT_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
        )
        stream.start()
        try:
            while True:
                chunk = await speaker_queue.get()
                self._cancel_playback = False

                for i in range(0, len(chunk), SPEAKER_SLICE_BYTES):
                    if self._cancel_playback:
                        break
                    part = chunk[i : i + SPEAKER_SLICE_BYTES]
                    self._speaker_rms = max(self._speaker_rms * 0.7, compute_rms(part))
                    self._speaking_until = time.monotonic() + ECHO_TAIL_SECONDS
                    await asyncio.to_thread(stream.write, part)
        finally:
            stream.stop()
            stream.close()'''