import os
from pathlib import Path
import shutil
import subprocess
import sys
from google.genai import types

HOME = Path.home()
BASE_FOLDERS = {
    "desktop": HOME / "OneDrive" / "Desktop" if (HOME / "OneDrive" / "Desktop").exists() else HOME / "Desktop",
    "documents": HOME / "OneDrive" / "Documents" if (HOME / "OneDrive" / "Documents").exists() else HOME / "Documents",
    "downloads": HOME / "Downloads",
    "pictures": HOME / "Pictures",
    "jarvis": Path.cwd(),
    "project": Path.cwd(),
}

FILES_TOOL_NAMES = {
    "create_folder",
    "list_files",
    "move_files",
    "rename_item",
    "run_code_file",
}

_STATE: dict[str, Path | None] = {"last_file": None}


def set_last_file(path: Path) -> None:
    _STATE["last_file"] = path.resolve()


def get_last_file() -> Path | None:
    return _STATE["last_file"]


def _ps_quote(value: str) -> str:
    return value.replace("'", "''")


def resolve_dir(location: str = "desktop", folder_name: str = "") -> Path:
    """Resolve a friendly Windows location (desktop, downloads, etc.) + optional subfolder."""
    raw_loc = (location or "desktop").strip()
    raw_sub = (folder_name or "").strip()
    if raw_sub.lower() in (".", "none", "root"):
        raw_sub = ""

    candidate = Path(raw_loc)
    if candidate.is_absolute():
        base = candidate
    else:
        normalized = raw_loc.replace("\\", "/")
        parts = [p for p in normalized.split("/") if p]
        if parts and parts[0].lower() in BASE_FOLDERS:
            base = BASE_FOLDERS[parts[0].lower()]
            if len(parts) > 1:
                base = base / Path(*parts[1:])
        else:
            # If user passed a folder name inside location directly, default under Desktop
            base = BASE_FOLDERS["desktop"] / normalized

    return (base / raw_sub.lstrip("/\\")) if raw_sub else base


def create_folder(folder_name: str, location: str = "desktop") -> str:
    clean = (folder_name or "").strip()
    if not clean:
        return "Folder name cannot be empty."
    target = resolve_dir(location, clean)
    target.mkdir(parents=True, exist_ok=True)
    return f"Created folder at '{target}'."


def list_files(location: str = "desktop", folder_name: str = "") -> str:
    target = resolve_dir(location, folder_name)
    if not target.exists():
        return f"Folder '{target}' does not exist."
    items = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not items:
        return f"'{target}' is empty."
    lines = [f"[DIR] {p.name}" if p.is_dir() else p.name for p in items[:40]]
    extra = f"\n...and {len(items) - 40} more items." if len(items) > 40 else ""
    return f"Contents of '{target}':\n" + "\n".join(lines) + extra


def move_files(
    items: str,
    dest_folder: str,
    source_location: str = "desktop",
    source_folder: str = "",
    dest_location: str = "desktop",
) -> str:
    src_dir = resolve_dir(source_location, source_folder)
    if not src_dir.exists():
        return f"Source folder '{src_dir}' does not exist."

    dst_dir = resolve_dir(dest_location, dest_folder)
    dst_dir.mkdir(parents=True, exist_ok=True)

    raw_tokens = [t.strip().strip('"').strip("'") for t in (items or "").split(",") if t.strip()]
    if not raw_tokens:
        return "Please specify which files or patterns (like '*.pdf') to move."

    to_move: list[Path] = []
    not_found: list[str] = []

    for token in raw_tokens:
        low = token.lower()
        if low in ("all", "everything", "sab", "all files"):
            to_move.extend(p for p in src_dir.iterdir() if p.is_file())
        elif "*" in token or "?" in token:
            matches = [p for p in src_dir.glob(token) if p.is_file()]
            if matches:
                to_move.extend(matches)
            else:
                not_found.append(token)
        else:
            match = next((p for p in src_dir.iterdir() if p.name.lower() == low), None)
            if match:
                to_move.append(match)
            else:
                not_found.append(token)

    # Deduplicate while preserving order
    unique_items = list(dict.fromkeys(p.resolve() for p in to_move))
    moved: list[str] = []
    skipped: list[str] = []

    for src in unique_items:
        if src == dst_dir.resolve():
            skipped.append(f"{src.name} (is destination)")
            continue
        dst = dst_dir / src.name
        if dst.exists():
            skipped.append(f"{src.name} (already exists)")
            continue
        shutil.move(str(src), str(dst))
        moved.append(src.name)

    parts = []
    if moved:
        parts.append(f"Moved {len(moved)} item(s) into '{dst_dir}': {', '.join(moved[:10])}")
    if skipped:
        parts.append(f"Skipped: {', '.join(skipped[:5])}")
    if not_found:
        parts.append(f"Not found in '{src_dir}': {', '.join(not_found)}")
    return " | ".join(parts) if parts else "No matching files were moved."


def rename_item(old_name: str, new_name: str, location: str = "desktop", folder_name: str = "") -> str:
    base = resolve_dir(location, folder_name)
    if not base.exists():
        return f"Folder '{base}' does not exist."
    src = next((p for p in base.iterdir() if p.name.lower() == old_name.strip().lower()), None)
    if not src:
        return f"Could not find '{old_name}' inside '{base}'."
    dst = base / new_name.strip()
    if dst.exists():
        return f"'{new_name}' already exists inside '{base}'."
    src.rename(dst)
    return f"Renamed '{src.name}' to '{dst.name}'."


def run_code_file(filename: str = "", location: str = "desktop", folder_name: str = "") -> str:
    """Run a code file in a visible PowerShell window (or open .html in browser)."""
    clean_name = (filename or "").strip()
    if not clean_name:
        target = get_last_file()
        if not target or not target.exists():
            return "No recent code file found. Ask the user which file name and folder to run."
    else:
        candidate = Path(clean_name)
        target = candidate if candidate.is_absolute() else resolve_dir(location, folder_name) / clean_name

    if not target.exists():
        return f"File not found: '{target}'."

    ext = target.suffix.lower()
    if ext in (".html", ".htm"):
        os.startfile(str(target))
        return f"Opened '{target.name}' in the browser."

    fname = _ps_quote(target.name)
    stem = _ps_quote(target.stem)

    if ext == ".py":
        py_exe = _ps_quote(sys.executable)
        ps_cmd = f"& '{py_exe}' '{fname}'"
    elif ext == ".java":
        ps_cmd = f"javac '{fname}'; if ($LASTEXITCODE -eq 0) {{ java '{stem}' }}"
    elif ext == ".c":
        ps_cmd = f"gcc '{fname}' -o '{stem}.exe'; if ($LASTEXITCODE -eq 0) {{ & '.\\{stem}.exe' }}"
    elif ext == ".cpp":
        ps_cmd = f"g++ '{fname}' -o '{stem}.exe'; if ($LASTEXITCODE -eq 0) {{ & '.\\{stem}.exe' }}"
    elif ext == ".js":
        ps_cmd = f"node '{fname}'"
    else:
        return f"Running '{ext}' files is not supported yet. Supported: .py, .java, .c, .cpp, .js, .html."

    subprocess.Popen(
        ["powershell", "-NoExit", "-Command", ps_cmd],
        cwd=str(target.parent),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    set_last_file(target)
    return f"Launched '{target}' in a new PowerShell window."


def execute_files_tool(name: str, args: dict) -> str:
    try:
        if name == "create_folder":
            return create_folder(args.get("folder_name", ""), args.get("location", "desktop"))
        if name == "list_files":
            return list_files(args.get("location", "desktop"), args.get("folder_name", ""))
        if name == "move_files":
            return move_files(
                items=args.get("items", ""),
                dest_folder=args.get("dest_folder", ""),
                source_location=args.get("source_location", "desktop"),
                source_folder=args.get("source_folder", ""),
                dest_location=args.get("dest_location", "desktop"),
            )
        if name == "rename_item":
            return rename_item(
                args.get("old_name", ""),
                args.get("new_name", ""),
                args.get("location", "desktop"),
                args.get("folder_name", ""),
            )
        if name == "run_code_file":
            return run_code_file(
                args.get("filename", ""),
                args.get("location", "desktop"),
                args.get("folder_name", ""),
            )
        return f"Unknown file tool: {name}"
    except Exception as exc:
        return f"File operation failed: {exc}"


FILES_DECLARATIONS = [
    types.FunctionDeclaration(
        name="create_folder",
        description="Create a new folder on Desktop, Downloads, Documents, Pictures, project folder, or any full path.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "folder_name": types.Schema(type=types.Type.STRING, description="Name (or nested path) of the folder to create."),
                "location": types.Schema(type=types.Type.STRING, description="Base location: desktop, downloads, documents, pictures, jarvis, or absolute path. Defaults to desktop."),
            },
            required=["folder_name"],
        ),
    ),
    types.FunctionDeclaration(
        name="list_files",
        description="List files and folders inside a location/folder.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "location": types.Schema(type=types.Type.STRING, description="Base location (desktop, downloads, documents, jarvis, etc.)."),
                "folder_name": types.Schema(type=types.Type.STRING, description="Optional subfolder name."),
            },
        ),
    ),
    types.FunctionDeclaration(
        name="move_files",
        description="Move specific files/folders, wildcard patterns (e.g. '*.pdf', '*.png'), or 'all' files into a destination folder (creates destination folder if missing).",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "items": types.Schema(type=types.Type.STRING, description="Comma-separated filenames, wildcard pattern like '*.pdf', or 'all'."),
                "dest_folder": types.Schema(type=types.Type.STRING, description="Destination folder name."),
                "source_location": types.Schema(type=types.Type.STRING, description="Source base location (default: desktop)."),
                "source_folder": types.Schema(type=types.Type.STRING, description="Optional source subfolder."),
                "dest_location": types.Schema(type=types.Type.STRING, description="Destination base location (default: desktop)."),
            },
            required=["items", "dest_folder"],
        ),
    ),
    types.FunctionDeclaration(
        name="rename_item",
        description="Rename a file or folder.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "old_name": types.Schema(type=types.Type.STRING, description="Current file or folder name."),
                "new_name": types.Schema(type=types.Type.STRING, description="New file or folder name."),
                "location": types.Schema(type=types.Type.STRING, description="Base location (default: desktop)."),
                "folder_name": types.Schema(type=types.Type.STRING, description="Optional subfolder."),
            },
            required=["old_name", "new_name"],
        ),
    ),
    types.FunctionDeclaration(
        name="run_code_file",
        description="Run a code file (.py, .java, .c, .cpp, .js) in a new visible PowerShell window, or open .html in browser. Leave filename empty to run the last generated/saved code file.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "filename": types.Schema(type=types.Type.STRING, description="Optional file name or full path. Leave empty for the last saved file."),
                "location": types.Schema(type=types.Type.STRING, description="Base location if filename is not empty (default: desktop)."),
                "folder_name": types.Schema(type=types.Type.STRING, description="Optional subfolder containing the file."),
            },
        ),
    ),
]