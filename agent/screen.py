"""Screen helper for JARVIS's Claude Code mode: look at and operate the screen from a shell.

Usage (coordinates are pixels in the screenshot image):
  screen.py shot                      save the screen to .screens/latest.jpg, then Read that file
  screen.py zoom X1 Y1 X2 Y2          save a close-up of a region to .screens/zoom.jpg
  screen.py click X Y                 also: double, triple, right, middle, move
  screen.py drag X1 Y1 X2 Y2
  screen.py scroll X Y down [N]       direction: up, down, left, right; N clicks (default 3)
  screen.py type "text to type"
  screen.py key ctrl+l [N]            key or combo, optionally pressed N times
  screen.py wait SECONDS
  screen.py open TARGET               launch an app, file, folder, URL or link like spotify: and bring
                                      its new window to the front
  screen.py windows                   list the titles of open windows
  screen.py focus "title"             bring the window whose title contains this text to the front
"""
from __future__ import annotations

import base64
import sys
import time
from pathlib import Path

import pyautogui

import computer

SHOTS = Path(__file__).resolve().parent / ".screens"
POINT_ACTIONS = {
    "click": "left_click", "double": "double_click", "triple": "triple_click",
    "right": "right_click", "middle": "middle_click", "move": "mouse_move",
}


def save(img: dict, name: str) -> str:
    SHOTS.mkdir(exist_ok=True)
    path = SHOTS / name
    path.write_bytes(base64.b64decode(img["b64"]))
    return f"Saved {path.as_posix()} ({img['w']}x{img['h']}). Read this file to see it."


def numbers(args: list[str], count: int, cmd: str) -> list[int]:
    if len(args) < count:
        raise computer.ActionError(f"{cmd} needs {count} numbers")
    try:
        return [int(round(float(a))) for a in args[:count]]
    except ValueError:
        raise computer.ActionError(f"{cmd} needs {count} numbers") from None


def _open_windows() -> list[tuple[int, str]]:
    """Visible top-level windows with a title (Windows only)."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value not in ("Program Manager", "Windows Input Experience"):
                    found.append((hwnd, buf.value))
        return True

    user32.EnumWindows(visit, 0)
    return found


def focus(title: str) -> str:
    """Bring a window to the front. Windows keeps apps opened by background programs behind others."""
    computer.overlay.notify("caption", text=f"Switching to {title.strip()[:50]}", kind="action")
    if not computer.IS_WIN:
        raise computer.ActionError("focus is only available on Windows")
    import ctypes

    user32 = ctypes.windll.user32
    want = title.strip().lower()
    matches = []
    deadline = time.monotonic() + 8  # a just-launched app can take a few seconds to show its window
    while True:
        wins = _open_windows()
        # Best match first: the exact title, then a title starting with the text, then one containing it.
        matches = ([(h, t) for h, t in wins if t.strip().lower() == want]
                   or [(h, t) for h, t in wins if want and t.strip().lower().startswith(want)]
                   or [(h, t) for h, t in wins if want and want in t.lower()])
        if matches or time.monotonic() > deadline:
            break
        time.sleep(0.25)
    if not matches:
        raise computer.ActionError(f"no open window title contains {title!r}; run `windows` to list them")
    hwnd, name = matches[0]
    ok = _bring_forward(hwnd)
    return f"Focused: {name}" if ok else f"Windows didn't let me focus {name!r}; click its taskbar button instead."


def _bring_forward(hwnd: int) -> bool:
    import ctypes

    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    user32.keybd_event(0x12, 0, 0, 0)  # tap Alt: Windows then allows this process to change the foreground window
    user32.keybd_event(0x12, 0, 2, 0)
    ok = bool(user32.SetForegroundWindow(hwnd))
    user32.BringWindowToTop(hwnd)
    return ok


def open_target(target: str) -> str:
    """Launch something and bring the window it opens to the front (Windows hides apps started in the background)."""
    computer.overlay.notify("caption", text=f"Opening {target.strip()[:60]}", kind="action")
    import os

    target = target.strip().strip('"')
    if not target:
        raise computer.ActionError("open needs something to open, like notepad or https://example.com")
    if not computer.IS_WIN:
        import subprocess
        subprocess.Popen(["open", target] if computer.IS_MAC else ["xdg-open", target])
        return f"Opened {target}."
    before = {h for h, _ in _open_windows()}
    try:
        os.startfile(target)
    except OSError as e:
        raise computer.ActionError(f"couldn't open {target!r}: {e.strerror or e}") from None
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        time.sleep(0.3)
        new = [(h, t) for h, t in _open_windows() if h not in before]
        if new:
            hwnd, title = new[0]
            time.sleep(0.3)  # let it finish drawing
            return f"Opened and focused: {title}" if _bring_forward(hwnd) else f"Opened: {title} (click it to bring it forward)"
    return f"Opened {target}; no new window appeared (it may reuse a window that was already open; use focus)."


def run(cmd: str, args: list[str]) -> str:
    if cmd == "open":
        return open_target(" ".join(args))
    if cmd == "windows":
        if not computer.IS_WIN:
            raise computer.ActionError("windows is only available on Windows")
        return "\n".join(t for _, t in _open_windows()) or "No windows."
    if cmd == "focus":
        return focus(" ".join(args))
    if cmd == "shot":
        return save(computer.screenshot(), "latest.jpg")
    if cmd == "zoom":
        return save(computer.zoom(numbers(args, 4, cmd)), "zoom.jpg")
    if cmd in POINT_ACTIONS:
        x, y = numbers(args, 2, cmd)
        computer.execute(POINT_ACTIONS[cmd], {"coordinate": [x, y]})
    elif cmd == "drag":
        x1, y1, x2, y2 = numbers(args, 4, cmd)
        computer.execute("left_click_drag", {"start_coordinate": [x1, y1], "coordinate": [x2, y2]})
    elif cmd == "scroll":
        x, y = numbers(args, 2, cmd)
        direction = args[2].lower() if len(args) > 2 else "down"
        amount = numbers(args[3:], 1, cmd)[0] if len(args) > 3 else 3
        computer.execute("scroll", {"coordinate": [x, y], "scroll_direction": direction, "scroll_amount": amount})
    elif cmd == "type":
        computer.execute("type", {"text": " ".join(args)})
    elif cmd == "key":
        if not args:
            raise computer.ActionError("key needs a key name, like enter or ctrl+l")
        repeat = numbers(args[1:], 1, cmd)[0] if len(args) > 1 else 1
        computer.execute("key", {"text": args[0], "repeat": repeat})
    elif cmd == "wait":
        computer.execute("wait", {"duration": float(args[0]) if args else 1.0})
    else:
        raise computer.ActionError(f"unknown command {cmd!r}\n{__doc__}")
    return "OK"


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # window titles can hold any character
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    try:
        print(run(argv[0].lower(), argv[1:]))
        return 0
    except pyautogui.FailSafeException:
        print("Stopped: the mouse is in a screen corner (emergency stop). Ask the user before continuing.")
        return 3
    except (computer.ActionError, ValueError) as e:
        print(f"Error: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
