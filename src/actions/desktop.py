import ctypes
from datetime import datetime
import os
from pathlib import Path
import subprocess
import urllib.parse
import webbrowser
import psutil
from google.genai import types

# Windows virtual key codes for media & volume control
VK_CODES = {
    "volume_up": 0xAF,
    "volume_down": 0xAE,
    "volume_mute": 0xAD,
    "media_play_pause": 0xB3,
    "media_next": 0xB0,
    "media_prev": 0xB1,
}

APP_COMMANDS = {
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "vscode": "code",
    "vs code": "code",
    "chrome": "start chrome",
    "edge": "start msedge",
    "explorer": "explorer",
    "file explorer": "explorer",
    "files": "explorer",
    "settings": "start ms-settings:",
    "spotify": "start spotify:",
    "steam": "start steam://open/main",
    "discord": "start discord:",
    "terminal": "start wt",
    "cmd": "start cmd",
    "task manager": "taskmgr",
    "paint": "mspaint",
}

WEBSITE_MAP = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
    "leetcode": "https://leetcode.com",
    "whatsapp": "https://web.whatsapp.com",
    "instagram": "https://www.instagram.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://www.netflix.com",
}

HOME = Path.home()
FOLDER_MAP = {
    "desktop": HOME / "OneDrive" / "Desktop" if (HOME / "OneDrive" / "Desktop").exists() else HOME / "Desktop",
    "downloads": HOME / "Downloads",
    "documents": HOME / "OneDrive" / "Documents" if (HOME / "OneDrive" / "Documents").exists() else HOME / "Documents",
    "pictures": HOME / "Pictures",
    "jarvis": Path.cwd(),
    "project": Path.cwd(),
}


def _press_key(vk_code: int, times: int = 1) -> None:
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, 0x0002, 0)


def open_app(app_name: str) -> str:
    key = app_name.strip().lower()
    cmd = APP_COMMANDS.get(key)
    if not cmd:
        return f"I don't have a shortcut for '{app_name}' yet."
    subprocess.Popen(cmd, shell=True)
    return f"Opened {app_name}."


def open_website(site: str) -> str:
    cleaned = site.strip().lower()
    url = WEBSITE_MAP.get(cleaned)
    if not url:
        url = cleaned if cleaned.startswith(("http://", "https://")) else f"https://{cleaned}"
    webbrowser.open(url)
    return f"Opened {url}."


def search_web(query: str, platform: str = "google") -> str:
    encoded = urllib.parse.quote_plus(query.strip())
    plat = platform.strip().lower()
    if plat == "youtube":
        url = f"https://www.youtube.com/results?search_query={encoded}"
    else:
        url = f"https://www.google.com/search?q={encoded}"
    webbrowser.open(url)
    return f"Searched {plat} for '{query}'."


def control_system(action: str) -> str:
    act = action.strip().lower()
    if act == "lock_screen":
        ctypes.windll.user32.LockWorkStation()
        return "Locked the computer."
    if act in ("volume_up", "volume_down"):
        _press_key(VK_CODES[act], times=5)
        return f"Executed {act.replace('_', ' ')}."
    if act in VK_CODES:
        _press_key(VK_CODES[act], times=1)
        return f"Executed {act.replace('_', ' ')}."
    return f"Unknown system action: {action}"


def open_folder(folder_name: str) -> str:
    key = folder_name.strip().lower()
    target = FOLDER_MAP.get(key)
    if not target or not target.exists():
        return f"Folder '{folder_name}' not found."
    os.startfile(str(target))
    return f"Opened {key} folder."


def get_system_stats() -> str:
    cpu = psutil.cpu_percent(interval=0.4)
    ram = psutil.virtual_memory()
    bat = psutil.sensors_battery()
    parts = [
        f"CPU usage is {cpu:.0f}%",
        f"RAM usage is {ram.percent:.0f}% ({ram.used / (1024**3):.1f} GB of {ram.total / (1024**3):.1f} GB)",
    ]
    if bat is not None:
        status = "charging" if bat.power_plugged else "on battery"
        parts.append(f"Battery is at {bat.percent:.0f}% ({status})")
    return ". ".join(parts) + "."


def clipboard_action(action: str, text: str = "") -> str:
    act = action.strip().lower()
    if act == "read":
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        content = res.stdout.strip()
        if not content:
            return "Clipboard is currently empty."
        return f"Clipboard content: {content[:1500]}"
    if act == "copy":
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"],
            input=text,
            text=True,
            timeout=3,
        )
        return "Copied text to clipboard."
    return f"Unknown clipboard action: {action}"


def run_shortcut(shortcut_name: str) -> str:
    name = shortcut_name.strip().lower().replace(" ", "_")
    if name in ("coding_mode", "coding", "dev_mode"):
        subprocess.Popen("code", shell=True)
        webbrowser.open("https://github.com")
        webbrowser.open("https://leetcode.com")
        return "Activated coding mode: opened VS Code, GitHub, and LeetCode."
    if name in ("gaming_mode", "gaming"):
        subprocess.Popen("start steam://open/main", shell=True)
        return "Activated gaming mode: launched Steam."
    if name in ("study_mode", "study"):
        webbrowser.open("https://www.youtube.com")
        subprocess.Popen("notepad", shell=True)
        return "Activated study mode: opened YouTube and Notepad."
    return f"Unknown shortcut '{shortcut_name}'. Available: coding_mode, gaming_mode, study_mode."


def get_current_time() -> str:
    now = datetime.now()
    return now.strftime("%I:%M %p, %A, %d %B %Y")


def execute_tool(name: str, args: dict) -> str:
    """Route Gemini tool calls to local Windows actions."""
    try:
        if name == "open_app":
            return open_app(args.get("app_name", ""))
        if name == "open_website":
            return open_website(args.get("site", ""))
        if name == "search_web":
            return search_web(args.get("query", ""), args.get("platform", "google"))
        if name == "control_system":
            return control_system(args.get("action", ""))
        if name == "open_folder":
            return open_folder(args.get("folder_name", ""))
        if name == "get_system_stats":
            return get_system_stats()
        if name == "clipboard_action":
            return clipboard_action(args.get("action", "read"), args.get("text", ""))
        if name == "run_shortcut":
            return run_shortcut(args.get("shortcut_name", ""))
        if name == "get_current_time":
            return get_current_time()
        return f"Unknown tool: {name}"
    except Exception as exc:
        return f"Action failed: {exc}"


# Gemini Live Function Declarations
DESKTOP_TOOLS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="look_at_screen",
                description=(
                    "Capture a live screenshot of the user's computer screen so you can see what is "
                    "currently open, read errors/code, or explain anything on screen."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "reason": types.Schema(
                            type=types.Type.STRING,
                            description="What the user wants you to check on the screen.",
                        )
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="open_app",
                description="Open a Windows application (vscode, chrome, notepad, calculator, spotify, steam, discord, explorer, settings, terminal, task manager).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "app_name": types.Schema(
                            type=types.Type.STRING,
                            description="Name of the app to open.",
                        )
                    },
                    required=["app_name"],
                ),
            ),
            types.FunctionDeclaration(
                name="open_website",
                description="Open a website in the browser (youtube, github, leetcode, gmail, whatsapp, instagram, spotify, netflix, or any domain).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "site": types.Schema(
                            type=types.Type.STRING,
                            description="Website name or URL.",
                        )
                    },
                    required=["site"],
                ),
            ),
            types.FunctionDeclaration(
                name="search_web",
                description="Search for something on Google or YouTube in the browser.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(
                            type=types.Type.STRING,
                            description="Search query text.",
                        ),
                        "platform": types.Schema(
                            type=types.Type.STRING,
                            description="Either 'google' or 'youtube'. Defaults to 'google'.",
                        ),
                    },
                    required=["query"],
                ),
            ),
            types.FunctionDeclaration(
                name="control_system",
                description="Control Windows volume, media playback, or lock screen.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "action": types.Schema(
                            type=types.Type.STRING,
                            description="One of: volume_up, volume_down, volume_mute, media_play_pause, media_next, media_prev, lock_screen.",
                        )
                    },
                    required=["action"],
                ),
            ),
            types.FunctionDeclaration(
                name="open_folder",
                description="Open a common folder in Windows File Explorer (desktop, downloads, documents, pictures, jarvis).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "folder_name": types.Schema(
                            type=types.Type.STRING,
                            description="Folder name: desktop, downloads, documents, pictures, or jarvis.",
                        )
                    },
                    required=["folder_name"],
                ),
            ),
            types.FunctionDeclaration(
                name="get_system_stats",
                description="Check current laptop battery percentage, charging state, CPU usage, and RAM usage.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={},
                ),
            ),
            types.FunctionDeclaration(
                name="clipboard_action",
                description="Read what is currently copied in the Windows clipboard, or copy new text to the clipboard.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "action": types.Schema(
                            type=types.Type.STRING,
                            description="Either 'read' or 'copy'.",
                        ),
                        "text": types.Schema(
                            type=types.Type.STRING,
                            description="Text to copy (only needed when action is 'copy').",
                        ),
                    },
                    required=["action"],
                ),
            ),
            types.FunctionDeclaration(
                name="run_shortcut",
                description="Run a multi-step custom routine: coding_mode (VS Code + GitHub + LeetCode), gaming_mode (Steam), or study_mode (YouTube + Notepad).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "shortcut_name": types.Schema(
                            type=types.Type.STRING,
                            description="One of: coding_mode, gaming_mode, study_mode.",
                        )
                    },
                    required=["shortcut_name"],
                ),
            ),
            types.FunctionDeclaration(
                name="get_current_time",
                description="Get the current local time and date.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={},
                ),
            ),
        ]
    )
]