from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import time
import httpx
from google.genai import types
from actions.files import resolve_dir, set_last_file

NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

MODEL_CHAINS = {
    "coding": [
        "qwen/qwen4-35b-a3b",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    ],
    "study": [
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "qwen/qwen4-35b-a3b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    ],
}

SYSTEM_PROMPTS = {
    "study": (
        "You are an expert university professor teaching a Computer Engineering student. "
        "Keep internal reasoning brief and go straight to the final answer. "
        "Give a clear, structured, step-by-step deep explanation with examples and key takeaways in Markdown."
    ),
    "code_file": (
        "You are an expert software engineer. Keep internal reasoning brief. "
        "Output ONLY clean, complete, runnable source code inside a single code block with brief helpful comments. "
        "Do not add prose before or after the code."
    ),
}

STUDY_OUTPUT_DIR = Path("outputs") / "study"
DEEP_BRAIN_TOOL_NAMES = {"ask_deep_brain", "generate_code_file"}


def _stream_model(
    api_key: str,
    model: str,
    messages: list[dict],
    temperature: float,
    max_tokens: int = 4096,
    max_total_seconds: float = 75.0,
) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    timeout = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=15.0)

    content_parts: list[str] = []
    started_thinking = False
    started_writing = False
    start_time = time.monotonic()

    with httpx.Client(timeout=timeout) as client:
        with client.stream("POST", NVIDIA_API_URL, headers=headers, json=payload) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", errors="ignore")[:300]
                raise RuntimeError(f"HTTP {resp.status_code}: {body}")

            for raw_line in resp.iter_lines():
                if time.monotonic() - start_time > max_total_seconds:
                    raise TimeoutError(f"Exceeded {int(max_total_seconds)}s total time limit.")
                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}

                if (delta.get("reasoning_content") or delta.get("reasoning")) and not started_thinking:
                    print(f"  [Deep Brain | {model}] Thinking...", flush=True)
                    started_thinking = True

                content_tok = delta.get("content")
                if content_tok:
                    if not started_writing:
                        print(f"  [Deep Brain | {model}] Writing...", flush=True)
                        started_writing = True
                    content_parts.append(content_tok)

    answer = "".join(content_parts).strip()
    if not answer:
        raise ValueError("Model returned no final content.")
    return answer


def _run_with_fallback(mode: str, messages: list[dict], temperature: float) -> tuple[str, str]:
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("NVIDIA_API_KEY is missing in .env.")

    errors: list[str] = []
    for model in MODEL_CHAINS[mode]:
        t0 = time.monotonic()
        try:
            answer = _stream_model(api_key, model, messages, temperature)
            print(f"\n[Deep Brain] Done with {model} in {time.monotonic() - t0:.1f}s", flush=True)
            return answer, model
        except Exception as exc:
            err = f"{model} ({exc})"
            errors.append(err)
            print(f"  [Deep Brain Retry]: {err}", flush=True)

    raise RuntimeError("; ".join(errors))


def _extract_code(text: str) -> str:
    blocks = re.findall(r"```(?:[a-zA-Z0-9_+-]+)?\s*\n(.*?)```", text, flags=re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()
    return text.strip()


def ask_deep_brain(prompt: str, open_in_vscode: bool = True) -> str:
    """Save deep study explanations as Markdown under outputs/study/."""
    clean_prompt = prompt.strip()
    if not clean_prompt:
        return "TOOL_FAILED: Empty prompt received."

    messages = [
        {"role": "system", "content": SYSTEM_PROMPTS["study"]},
        {"role": "user", "content": clean_prompt},
    ]
    try:
        answer, used_model = _run_with_fallback("study", messages, temperature=0.5)
    except Exception as exc:
        print(f"\n[Deep Brain Error]: {exc}\n", flush=True)
        return (
            f"TOOL_FAILED: {exc}. Do NOT claim a file was saved or opened. "
            "Tell the user honestly that the explanation request failed."
        )

    STUDY_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = STUDY_OUTPUT_DIR / f"study_{stamp}.md"
    filepath.write_text(
        f"# Prompt\n{clean_prompt}\n\n> Model: `{used_model}`\n\n---\n\n{answer}\n",
        encoding="utf-8",
    )
    print(f"[Deep Brain] Saved study notes -> {filepath}\n", flush=True)

    if open_in_vscode:
        try:
            subprocess.Popen(f'code "{filepath.resolve()}"', shell=True)
        except Exception:
            pass

    return (
        f"Study notes saved to '{filepath}' and opened in VS Code. "
        f"Give a brief 2-4 sentence spoken summary:\n\n{answer[:1200]}"
    )


def generate_code_file(
    prompt: str,
    filename: str,
    location: str = "desktop",
    folder_name: str = "",
    open_in_vscode: bool = True,
) -> str:
    """Generate clean runnable code via NVIDIA NIM and save it to the user-chosen folder & filename."""
    clean_prompt = (prompt or "").strip()
    clean_file = (filename or "").strip()
    if not clean_prompt or not clean_file:
        return "TOOL_FAILED: Both prompt and filename are required."

    target_dir = resolve_dir(location, folder_name)
    target_dir.mkdir(parents=True, exist_ok=True)
    filepath = target_dir / clean_file

    extra_rule = ""
    if filepath.suffix.lower() == ".java":
        extra_rule = f"\nImportant: The file is named '{filepath.name}', so the public class name must be '{filepath.stem}'."

    messages = [
        {"role": "system", "content": SYSTEM_PROMPTS["code_file"]},
        {"role": "user", "content": f"{clean_prompt}{extra_rule}"},
    ]
    try:
        raw_answer, used_model = _run_with_fallback("coding", messages, temperature=0.25)
    except Exception as exc:
        print(f"\n[Deep Brain Error]: {exc}\n", flush=True)
        return (
            f"TOOL_FAILED: {exc}. Do NOT claim code was saved or opened. "
            "Tell the user honestly that generating the code failed."
        )

    code = _extract_code(raw_answer)
    filepath.write_text(code + "\n", encoding="utf-8")
    set_last_file(filepath)
    print(f"[Deep Brain] Saved runnable code ({used_model}) -> {filepath}\n", flush=True)

    if open_in_vscode:
        try:
            subprocess.Popen(f'code "{filepath.resolve()}"', shell=True)
        except Exception:
            pass

    return (
        f"Runnable code saved to '{filepath}' and opened in VS Code. "
        "It is now tracked as the last saved file, so if the user asks to run it, call run_code_file(). "
        "Give a 1-2 sentence confirmation and ask if they want you to run it."
    )


def execute_deep_brain_tool(name: str, args: dict) -> str:
    if name == "ask_deep_brain":
        return ask_deep_brain(
            prompt=args.get("prompt", ""),
            open_in_vscode=args.get("open_in_vscode", True),
        )
    if name == "generate_code_file":
        return generate_code_file(
            prompt=args.get("prompt", ""),
            filename=args.get("filename", ""),
            location=args.get("location", "desktop"),
            folder_name=args.get("folder_name", ""),
            open_in_vscode=args.get("open_in_vscode", True),
        )
    return f"Unknown deep brain tool: {name}"


DEEP_BRAIN_DECLARATIONS = [
    types.FunctionDeclaration(
        name="ask_deep_brain",
        description=(
            "Use the heavy NVIDIA model for deep step-by-step academic/study explanations "
            "(NOT for writing code files). Saves formatted Markdown notes under outputs/study/ and opens in VS Code."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "prompt": types.Schema(
                    type=types.Type.STRING,
                    description="The study/concept question to explain in depth.",
                ),
            },
            required=["prompt"],
        ),
    ),
    types.FunctionDeclaration(
        name="generate_code_file",
        description=(
            "Generate complete runnable source code and save it directly into the user-specified "
            "folder and filename (e.g. BubbleSort.java, app.py). ONLY call this after the user has "
            "told you which folder/location and filename to use."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "prompt": types.Schema(type=types.Type.STRING, description="Detailed description of the code to write."),
                "filename": types.Schema(type=types.Type.STRING, description="Target filename with extension, e.g. 'BubbleSort.java' or 'hello.py'."),
                "location": types.Schema(type=types.Type.STRING, description="Base location: desktop, downloads, documents, jarvis, or full path."),
                "folder_name": types.Schema(type=types.Type.STRING, description="Optional subfolder name inside location (created automatically if missing)."),
            },
            required=["prompt", "filename"],
        ),
    ),
]
'''from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import time
import httpx
from google.genai import types

NVIDIA_API_URL = "https://integrate.api.nvidia.com/v1/chat/completions"

MODEL_CHAINS = {
    "coding": [
        "qwen/qwen4-35b-a3b",
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    ],
    "study": [
        "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "qwen/qwen4-35b-a3b",
        "nvidia/nemotron-3.5-lightning-30b-a3b",
    ],
}

SYSTEM_PROMPTS = {
    "coding": (
        "You are an expert senior software engineer and DSA mentor. "
        "Keep internal reasoning brief and go straight to the final answer. "
        "Provide clean, well-commented, production-quality code with time/space complexity "
        "and a concise explanation in Markdown."
    ),
    "study": (
        "You are an expert university professor teaching a Computer Engineering student. "
        "Keep internal reasoning brief and go straight to the final answer. "
        "Give a clear, structured, step-by-step deep explanation with examples and key takeaways in Markdown."
    ),
}

OUTPUT_DIR = Path("outputs")
DEEP_BRAIN_TOOL_NAMES = {"ask_deep_brain"}


def _stream_model(
    api_key: str,
    model: str,
    messages: list[dict],
    temperature: float,
    max_tokens: int = 4096,
    max_total_seconds: float = 75.0,
) -> str:
    """Stream completion from NVIDIA NIM and return clean final content."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    timeout = httpx.Timeout(connect=10.0, read=30.0, write=15.0, pool=15.0)

    content_parts: list[str] = []
    started_thinking = False
    started_writing = False
    start_time = time.monotonic()

    with httpx.Client(timeout=timeout) as client:
        with client.stream("POST", NVIDIA_API_URL, headers=headers, json=payload) as resp:
            if resp.status_code != 200:
                body = resp.read().decode("utf-8", errors="ignore")[:300]
                raise RuntimeError(f"HTTP {resp.status_code}: {body}")

            for raw_line in resp.iter_lines():
                if time.monotonic() - start_time > max_total_seconds:
                    raise TimeoutError(f"Exceeded {int(max_total_seconds)}s total time limit.")

                line = raw_line.strip()
                if not line or not line.startswith("data:"):
                    continue

                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break

                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                choices = chunk.get("choices") or []
                if not choices:
                    continue

                delta = choices[0].get("delta") or {}

                reasoning_tok = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning_tok and not started_thinking:
                    print(f"  [Deep Brain | {model}] Thinking...", flush=True)
                    started_thinking = True

                content_tok = delta.get("content")
                if content_tok:
                    if not started_writing:
                        print(f"  [Deep Brain | {model}] Writing answer...", flush=True)
                        started_writing = True
                    content_parts.append(content_tok)

    answer = "".join(content_parts).strip()
    if not answer:
        raise ValueError("Model returned no final content (likely used all tokens on reasoning).")
    return answer


def ask_deep_brain(prompt: str, mode: str = "study", open_in_vscode: bool = True) -> str:
    """Send heavy coding or deep study queries to NVIDIA NIM (streaming + fallback) and save Markdown."""
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not api_key:
        msg = (
            "TOOL_FAILED: NVIDIA_API_KEY is missing in .env. "
            "Do NOT claim a file was saved or opened; tell the user to check .env."
        )
        print(f"\n[Deep Brain Error]: {msg}\n", flush=True)
        return msg

    clean_prompt = prompt.strip()
    if not clean_prompt:
        return "TOOL_FAILED: Empty prompt received."

    selected_mode = "coding" if mode.strip().lower() == "coding" else "study"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPTS[selected_mode]},
        {"role": "user", "content": clean_prompt},
    ]
    temperature = 0.3 if selected_mode == "coding" else 0.5

    answer = ""
    used_model = ""
    errors: list[str] = []

    for model in MODEL_CHAINS[selected_mode]:
        t0 = time.monotonic()
        try:
            answer = _stream_model(api_key, model, messages, temperature)
            used_model = model
            print(f"\n[Deep Brain] Done with {model} in {time.monotonic() - t0:.1f}s", flush=True)
            break
        except Exception as exc:
            err = f"{model} ({exc})"
            errors.append(err)
            print(f"  [Deep Brain Retry]: {err}", flush=True)

    if not answer:
        details = "; ".join(errors)
        print(f"\n[Deep Brain Error]: All models failed -> {details}\n", flush=True)
        return (
            f"TOOL_FAILED: All NVIDIA models failed ({details}). "
            "Do NOT claim you saved or opened any file or code. "
            "Tell the user honestly that the deep brain request failed right now."
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filepath = OUTPUT_DIR / f"{selected_mode}_{stamp}.md"
    filepath.write_text(
        f"# Prompt\n{clean_prompt}\n\n> Model: `{used_model}`\n\n---\n\n{answer}\n",
        encoding="utf-8",
    )

    print(f"[Deep Brain] Saved full answer -> {filepath}\n", flush=True)

    if open_in_vscode:
        try:
            subprocess.Popen(f'code "{filepath.resolve()}"', shell=True)
        except Exception:
            pass

    preview = answer[:1200]
    return (
        f"Full {selected_mode} answer saved to '{filepath}' and opened in VS Code. "
        f"Give the user a brief 2-4 sentence spoken summary based on this response, "
        f"and let them know the full details/code are open in VS Code:\n\n{preview}"
    )


def execute_deep_brain_tool(name: str, args: dict) -> str:
    if name == "ask_deep_brain":
        return ask_deep_brain(
            prompt=args.get("prompt", ""),
            mode=args.get("mode", "study"),
            open_in_vscode=args.get("open_in_vscode", True),
        )
    return f"Unknown deep brain tool: {name}"


DEEP_BRAIN_DECLARATIONS = [
    types.FunctionDeclaration(
        name="ask_deep_brain",
        description=(
            "Use the heavy NVIDIA AI model for complex coding tasks, DSA problems, debugging, "
            "or deep step-by-step academic/study explanations. Saves the full formatted Markdown "
            "response and opens it in VS Code."
        ),
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "prompt": types.Schema(
                    type=types.Type.STRING,
                    description="The detailed coding or study question to solve.",
                ),
                "mode": types.Schema(
                    type=types.Type.STRING,
                    description="Either 'coding' (for code, algorithms, debugging) or 'study' (for deep concept explanations).",
                ),
            },
            required=["prompt", "mode"],
        ),
    )
]'''