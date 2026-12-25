import asyncio
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

# 1. Load your secret API key from .env
load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("Missing GEMINI_API_KEY! Check your .env file.")

# 2. Connect to Google's Gemini API (v1beta is required for Live API)
client = genai.Client(
    api_key=API_KEY,
    http_options={"api_version": "v1beta"},
)

MODEL = "gemini-live-1"


async def run_jarvis():
    # 3. Native audio model requires AUDIO modality; transcription lets us read it in terminal
    config = types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        output_audio_transcription=types.AudioTranscriptionConfig(),
        system_instruction=(
            "You are JARVIS, a sharp, concise, and helpful personal AI assistant. "
            "Keep replies short and natural, as if speaking out loud."
        ),
    )

    print("Connecting to JARVIS...")

    # 4. Open a live two-way WebSocket connection
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        print("JARVIS is online! Type 'quit' to exit.\n")

        # 5. Keep chatting until you type 'quit'
        while True:
            user_input = await asyncio.to_thread(input, "You: ")
            if user_input.strip().lower() in {"quit", "exit"}:
                print("JARVIS: Shutting down. Goodbye.")
                break

            await session.send_realtime_input(text=user_input)

            print("JARVIS: ", end="", flush=True)
            async for response in session.receive():
                sc = response.server_content
                if sc and sc.output_transcription and sc.output_transcription.text:
                    print(sc.output_transcription.text, end="", flush=True)
                if sc and sc.turn_complete:
                    break
            print("\n")


if __name__ == "__main__":
    asyncio.run(run_jarvis())