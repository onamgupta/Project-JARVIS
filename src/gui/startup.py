import os
from pathlib import Path
import subprocess
import sys

SHORTCUT_NAME = "Project-JARVIS.lnk"


def _ps_quote(value: str) -> str:
    return value.replace("'", "''")


def get_shortcut_path() -> Path:
    appdata = os.getenv("APPDATA")
    if not appdata:
        return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / SHORTCUT_NAME
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / SHORTCUT_NAME


def _resolve_pythonw(project_root: Path) -> Path:
    candidates = [
        project_root / ".venv" / "Scripts" / "pythonw.exe",
        Path(sys.executable).with_name("pythonw.exe"),
        Path(sys.executable),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return Path(sys.executable)


def is_startup_enabled() -> bool:
    if sys.platform != "win32":
        return False
    return get_shortcut_path().exists()


def set_startup_enabled(enabled: bool, project_root: Path) -> bool:
    """Create or remove the Windows Startup shortcut for silent auto-launch."""
    if sys.platform != "win32":
        raise RuntimeError("Startup toggle is only supported on Windows.")

    shortcut = get_shortcut_path()
    if not enabled:
        shortcut.unlink(missing_ok=True)
        return False

    shortcut.parent.mkdir(parents=True, exist_ok=True)
    pythonw = _resolve_pythonw(project_root).resolve()
    main_script = (project_root / "src" / "main.py").resolve()
    if not main_script.exists():
        raise FileNotFoundError(f"Could not find entry point: {main_script}")

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{_ps_quote(str(shortcut))}'); "
        f"$sc.TargetPath = '{_ps_quote(str(pythonw))}'; "
        f"$sc.Arguments = '\"{_ps_quote(str(main_script))}\"'; "
        f"$sc.WorkingDirectory = '{_ps_quote(str(project_root.resolve()))}'; "
        "$sc.Description = 'Project-JARVIS Voice Assistant'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        check=True,
        timeout=10,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return shortcut.exists()