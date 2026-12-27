import asyncio
import logging
import os
import warnings
from dotenv import load_dotenv

# Silence noisy third-party logs for a clean terminal UI
warnings.filterwarnings("ignore")
for noisy in ("google", "google_genai", "httpx", "websockets", "urllib3"):
    logging.getLogger(noisy).setLevel(logging.ERROR)

from core.config import SILENCE_SLEEP_SECONDS
from core.live_engine import JarvisLiveEngine
from core.wake_word import WakeWordListener

#Remove-Item outputs\*.md

async def main() -> None:
    load_dotenv()
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY in .env")

    wake_listener = WakeWordListener()
    engine = JarvisLiveEngine(api_key=api_key)

    while True:
        print("\n[SLEEPING] Say 'Jarvis' or 'Hey Jarvis' to wake me up... (Ctrl+C to exit)")
        await wake_listener.wait_for_wake_word()

        try:
            await engine.run_awake_session()
        except Exception as exc:
            print(f"\n[OFFLINE] Connection lost ({exc}). Returning to sleep...")
            await asyncio.sleep(1.5)
            continue

        print(f"\n[OFFLINE] Inactive for {int(SILENCE_SLEEP_SECONDS)}s. Going offline.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n[OFFLINE] Shutting down JARVIS. Goodbye.")

'''asyncio: Python ko ek saath multiple kaam (jaise tumhara input wait karna + internet connection zinda rakhna) bina hang hue karne deta hai.

os aur load_dotenv: .env file se tumhari secret API key read karne ke liye.

genai aur types: Google ki official library jo Gemini se connect karti hai.'''

'''import asyncio
import os
from dotenv import load_dotenv
from google import genai
from google.genai import types'''


# 1. Load your secret API key from .env
'''load_dotenv() tumhari .env file kholta hai aur os.getenv(...) usme se GEMINI_API_KEY nikal leta hai.

Agar key nahi mili (ya .env khali hai), toh program aage badhne ke bajaye turant error dikha kar ruk jayega.'''


'''load_dotenv()
API_KEY = os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise ValueError("Missing GEMINI_API_KEY! Check your .env file.")'''


# 2. Connect to Google's Gemini API (v1beta is required for Live API)
'''Yeh Google ke server se baat karne ka client (connection object) banata hai.

api_version: "v1beta" zaroori hai kyunki Live API abhi v1beta version pe hi chalti hai.'''


'''client = genai.Client(
    api_key=API_KEY,
    http_options={"api_version": "v1beta"},
)

MODEL = "gemini-live-1"
'''

'''response_modalities=[AUDIO]: gemini-live-1 ek native audio model hai, isliye woh sirf bolkar (audio mein) reply deta hai.

output_audio_transcription: Kyunki abhi humne speaker connect nahi kiya hai, yeh setting Gemini ko bolti hai ki "jo tu audio mein bol raha hai, uska text transcript bhi saath mein bhej de" taaki hum terminal pe padh sakein.

system_instruction: Yeh JARVIS ki personality set karta hai ki use kaise aur kitna short bolna hai.'''

'''async def run_jarvis():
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
        print("JARVIS is online! Type 'quit' to exit. n")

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
            print("n")


if __name__ == "__main__":
    asyncio.run(run_jarvis())'''