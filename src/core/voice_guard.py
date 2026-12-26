import time
import numpy as np
import sounddevice as sd
from scipy.fft import dct
from core.config import (
    CHANNELS,
    INPUT_SAMPLE_RATE,
    MEMORY_DIR,
    NOISE_MULTIPLIER,
    VOICE_SIMILARITY_THRESHOLD,
    VOICEPRINT_PATH,
)


def _hz_to_mel(hz: np.ndarray) -> np.ndarray:
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: np.ndarray) -> np.ndarray:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _build_mel_filterbank(n_fft: int = 512, n_mels: int = 26, sr: int = INPUT_SAMPLE_RATE):
    # Start at 100 Hz to ignore fan/AC low-frequency hum
    low_mel = _hz_to_mel(np.array([100.0]))[0]
    high_mel = _hz_to_mel(np.array([sr / 2.0]))[0]
    mel_points = np.linspace(low_mel, high_mel, n_mels + 2)
    hz_points = _mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sr).astype(int)

    fbank = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for m in range(1, n_mels + 1):
        left, center, right = bins[m - 1], bins[m], bins[m + 1]
        for k in range(left, center):
            fbank[m - 1, k] = (k - left) / max(1, center - left)
        for k in range(center, right):
            fbank[m - 1, k] = (right - k) / max(1, right - center)
    return fbank


MEL_FBANK = _build_mel_filterbank()


def extract_voiceprint(pcm_bytes: bytes) -> np.ndarray | None:
    """Extract a volume-invariant 26-dim MFCC voiceprint from 16 kHz PCM bytes."""
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < 1600:  # Need at least 100ms
        return None

    # Pre-emphasis filter removes DC bias & low-frequency fan hum
    emphasized = np.append(samples[0], samples[1:] - 0.97 * samples[:-1])

    frame_len, hop = 400, 160  # 25ms window, 10ms hop
    num_frames = 1 + (len(emphasized) - frame_len) // hop
    if num_frames < 5:
        return None

    indices = np.arange(frame_len)[None, :] + np.arange(num_frames)[:, None] * hop
    frames = emphasized[indices] * np.hamming(frame_len)

    # Keep only the top 50% loudest (voiced) frames
    energies = np.sum(frames ** 2, axis=1)
    active = frames[energies >= np.median(energies)]
    if len(active) < 3:
        active = frames

    power = (np.abs(np.fft.rfft(active, n=512)) ** 2) / 512.0
    mel_energy = np.maximum(np.dot(power, MEL_FBANK.T), 1e-10)
    mfcc = dct(np.log(mel_energy), type=2, axis=1, norm="ortho")[:, 1:14]  # Skip C0 (volume)

    vec = np.concatenate([np.mean(mfcc, axis=0), np.std(mfcc, axis=0)])
    norm = np.linalg.norm(vec)
    return (vec / norm) if norm > 1e-8 else None


class VoiceGuard:
    """Handles ambient noise calibration and owner-only speaker verification."""

    def __init__(self) -> None:
        MEMORY_DIR.mkdir(exist_ok=True)
        self.ambient_rms: float = 0.015
        self.owner_voiceprint: np.ndarray | None = None
        self._load_or_enroll()

    def _load_or_enroll(self) -> None:
        if VOICEPRINT_PATH.exists():
            self.owner_voiceprint = np.load(VOICEPRINT_PATH)
            return

        print("\n[SETUP] First-time voice enrollment (takes 10 seconds).")
        print("[SETUP] Speak naturally in your normal voice so JARVIS only obeys you.\n")
        prompts = [
            "Hey Jarvis, what is the weather like today?",
            "Jarvis, open my workspace and check my schedule.",
            "Stop speaking and listen to my next instruction.",
        ]
        embeddings = []
        for idx, phrase in enumerate(prompts, 1):
            input(f'  ({idx}/3) Press Enter, then say: "{phrase}" ')
            print("  Recording (3.5s)...")
            rec = sd.rec(
                int(3.5 * INPUT_SAMPLE_RATE),
                samplerate=INPUT_SAMPLE_RATE,
                channels=CHANNELS,
                dtype="int16",
            )
            sd.wait()
            vec = extract_voiceprint(rec.tobytes())
            if vec is not None:
                embeddings.append(vec)

        if not embeddings:
            raise RuntimeError("Voice enrollment failed—check your microphone.")

        avg = np.mean(embeddings, axis=0)
        self.owner_voiceprint = avg / np.linalg.norm(avg)
        np.save(VOICEPRINT_PATH, self.owner_voiceprint)
        print("[SETUP] Voiceprint saved! JARVIS is now locked to your voice.\n")

    def calibrate_room_noise(self, seconds: float = 1.5) -> None:
        """Measure background fan/room noise once at startup."""
        print("[SETUP] Stay quiet for 1.5s to calibrate room noise...")
        rec = sd.rec(
            int(seconds * INPUT_SAMPLE_RATE),
            samplerate=INPUT_SAMPLE_RATE,
            channels=CHANNELS,
            dtype="int16",
        )
        sd.wait()
        samples = rec.astype(np.float32) / 32768.0
        rms = float(np.sqrt(np.mean(samples * samples)))
        # Clamp between 0.006 and 0.025 so a random sound doesn't break calibration
        self.ambient_rms = min(0.025, max(0.006, rms))

    @property
    def speech_rms_threshold(self) -> float:
        return self.ambient_rms * NOISE_MULTIPLIER

    def is_owner(self, pcm_bytes: bytes, threshold: float | None = None) -> bool:
        from core.config import DEBUG_VOICE_GATE

        if self.owner_voiceprint is None:
            return True
        vec = extract_voiceprint(pcm_bytes)
        if vec is None:
            return False
        limit = VOICE_SIMILARITY_THRESHOLD if threshold is None else threshold
        similarity = float(np.dot(vec, self.owner_voiceprint))
        passed = similarity >= limit
        if DEBUG_VOICE_GATE:
            status = "ACCEPT" if passed else "REJECT"
            print(f"  [VoiceGate] {status} (similarity={similarity:.2f}, need>={limit})")
        return passed