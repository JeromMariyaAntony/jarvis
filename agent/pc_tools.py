"""Fast-path tools that skip pixel-by-pixel UI work: launch apps, open URLs, run shell commands.

These make Jarvis feel instant for common requests ("open Spotify", "play lo-fi on
YouTube", "how much disk space do I have?") while the computer toolset handles
everything visual.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from urllib.parse import urlparse

import pyautogui

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

ALLOW_SHELL = os.getenv("JARVIS_ALLOW_SHELL", "true").strip().lower() in ("1", "true", "yes", "on")
MAX_OUTPUT = 6000


class ToolInputError(Exception):
    pass


def _require_str(inp: dict, key: str, max_len: int = 4000) -> str:
    value = inp.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolInputError(f"'{key}' must be a non-empty string")
    if len(value) > max_len:
        raise ToolInputError(f"'{key}' is too long (max {max_len} characters)")
    return value.strip()


# --------------------------------------------------------------------------- tool definitions

TOOL_DEFS = [
    {
        "name": "say",
        "description": (
            "Speak a short message aloud to the user right now, before your turn ends. "
            "Use it once for a quick heads-up when starting a task that takes more than a few seconds "
            "(e.g. 'On it, opening Spotify.'), or to share something the user should hear mid-task. "
            "Your final reply is spoken automatically, so don't repeat it here."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string", "description": "One short spoken sentence."}},
            "required": ["text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "open_app",
        "description": (
            "Launch a desktop application by name, e.g. 'Spotify', 'Notepad', 'Calculator', 'Chrome', "
            "'Visual Studio Code', 'Settings'. Faster than clicking through the UI. The app opens and takes "
            "focus after a second or two; take a screenshot if you need to act inside it."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "Application name as it appears in the Start menu / Launchpad."}},
            "required": ["name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "open_url",
        "description": (
            "Open an http(s) URL in the user's default browser. Use for websites and in-site searches, e.g. "
            "https://www.youtube.com/results?search_query=lofi+beats or https://www.google.com/search?q=..."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "Full URL starting with http:// or https://"}},
            "required": ["url"],
            "additionalProperties": False,
        },
    },
]

SHELL_TOOL = {
    "name": "run_shell",
    "description": (
        ("Run a PowerShell command" if IS_WIN else "Run a bash command")
        + " on the user's computer with the user's permissions and return its output (stdout, stderr, exit code). "
        "Use for system info (battery, disk, IP, processes), files and folders, settings, volume, and automation that "
        "is faster than clicking. Prefer read-only commands. Never run destructive commands (deleting files, "
        "formatting, killing system processes, shutdown) without the user's explicit confirmation."
    ),
    "eager_input_streaming": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The command to run."},
            "timeout_seconds": {"type": "integer", "description": "Max seconds to wait (default 30, max 120)."},
        },
        "required": ["command"],
        "additionalProperties": False,
    },
}

if ALLOW_SHELL:
    TOOL_DEFS.append(SHELL_TOOL)

TOOL_NAMES = {t["name"] for t in TOOL_DEFS}


# --------------------------------------------------------------------------- implementations

def open_app(inp: dict) -> str:
    name = _require_str(inp, "name", 120)
    if IS_MAC:
        r = subprocess.run(["open", "-a", name], capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            raise ToolInputError(r.stderr.strip() or f"could not open {name}")
        return f"Opened {name}."
    if IS_WIN:
        # Same thing a person does: Start menu search, then Enter. Works for any installed app.
        pyautogui.press("win")
        time.sleep(0.6)
        pyautogui.write(name, interval=0.01)
        time.sleep(0.9)
        pyautogui.press("enter")
        return f"Launched '{name}' from the Start menu. It may take a moment to appear."
    exe = shutil.which(name.lower()) or shutil.which(name)
    if not exe:
        raise ToolInputError(f"'{name}' was not found on PATH")
    subprocess.Popen([exe], start_new_session=True)
    return f"Started {name}."


def open_url(inp: dict) -> str:
    url = _require_str(inp, "url", 2048)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ToolInputError("url must start with http:// or https://")
    webbrowser.open(url, new=2)
    return f"Opened {url} in the browser."


def run_shell(inp: dict) -> str:
    if not ALLOW_SHELL:
        raise ToolInputError("shell access is disabled (JARVIS_ALLOW_SHELL=false)")
    command = _require_str(inp, "command", 4000)
    timeout = inp.get("timeout_seconds", 30)
    if not isinstance(timeout, int):
        timeout = 30
    timeout = max(1, min(timeout, 120))
    if IS_WIN:
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
    else:
        argv = ["/bin/bash", "-lc", command]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                           cwd=os.path.expanduser("~"), encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout}s."
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + f"\n... [truncated {len(r.stdout) - MAX_OUTPUT} chars]"
    if len(err) > 2000:
        err = err[:2000] + "\n... [truncated]"
    parts = [f"exit code: {r.returncode}"]
    if out:
        parts.append(f"stdout:\n{out}")
    if err:
        parts.append(f"stderr:\n{err}")
    return "\n".join(parts)


HANDLERS = {"open_app": open_app, "open_url": open_url, "run_shell": run_shell}


def describe(name: str, inp: dict) -> str:
    inp = inp or {}
    if name == "open_app":
        return f"Open app {inp.get('name', '')}"
    if name == "open_url":
        return f"Open {inp.get('url', '')}"
    if name == "run_shell":
        return f"Run: {str(inp.get('command', ''))[:60]}"
    if name == "say":
        return "Speaking"
    return name
