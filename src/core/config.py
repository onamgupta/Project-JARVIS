from pathlib import Path

# Gemini Live API
API_VERSION = "v1beta"
MODEL_NAME = "gemini-live-1"
VOICE_NAME = "Charon"  # Options: Charon, Fenrir, Puck, Kore, Aoede

# Audio formats required by Gemini Live API
INPUT_SAMPLE_RATE = 16000    # Mic -> Gemini (16 kHz, 16-bit PCM mono)
OUTPUT_SAMPLE_RATE = 24000   # Gemini -> Speaker (24 kHz, 16-bit PCM mono)
CHANNELS = 1
MIC_CHUNK_SAMPLES = 1600     # 100ms chunks
SPEAKER_SLICE_BYTES = 1920   # 40ms slices

# Timing & Echo Protection
SILENCE_SLEEP_SECONDS = 15.0  # Auto-sleep after 15s of silence post-reply
ECHO_TAIL_SECONDS = 0.85      # Mute mic briefly after JARVIS stops so it never hears itself
PRE_ROLL_CHUNKS = 5           # 0.5s pre-roll so the first word isn't clipped
SPEECH_HANG_CHUNKS = 10       # 1.0s post-speech tail before returning to clean silence

BASE_SYSTEM_INSTRUCTION = (
    "You are JARVIS, a sharp, concise, and loyal personal AI assistant. "
    "You understand both English and Hindi naturally - reply in the language the user speaks. "
    "Keep replies brief and conversational, as if speaking out loud. "
    "Never read out markdown symbols or bullet points."
)