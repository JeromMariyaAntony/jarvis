"""Executes Claude computer-toolset actions (computer_toolset_20260801) on this machine.

Coordinates exchanged with the model live in "model space": the size of the
downscaled screenshots we send. Everything is converted to real screen
coordinates right before acting.
"""
from __future__ import annotations

import base64
import ctypes
import io
import math
import os
import sys
import time

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

# Make the process DPI-aware *before* pyautogui/mss load, so screenshots and
# mouse coordinates both use physical pixels on scaled (125%/150%) displays.
if IS_WIN:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

import mss  # noqa: E402
import pyautogui  # noqa: E402
import pyperclip  # noqa: E402
from PIL import Image  # noqa: E402

import overlay  # noqa: E402

# Slamming the mouse into a screen corner aborts the running action (emergency stop).
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.02
pyautogui.MINIMUM_SLEEP = 0.01  # smoother glides (default is 20 steps a second)

# The pointer glides to its target so the user can follow it; this is the longest glide in seconds (0 = jump).
GLIDE = max(0.0, float(os.getenv("JARVIS_CURSOR_GLIDE", "0.3")))

MAX_LONG_EDGE = int(os.getenv("JARVIS_SCREENSHOT_MAX_EDGE", "1366"))
JPEG_QUALITY = int(os.getenv("JARVIS_SCREENSHOT_QUALITY", "82"))


class ActionError(Exception):
    """An action could not be performed; the message is returned to the model."""


# --------------------------------------------------------------------------- geometry

def screen_size() -> tuple[int, int]:
    w, h = pyautogui.size()
    return int(w), int(h)


def model_size() -> tuple[int, int]:
    w, h = screen_size()
    scale = min(1.0, MAX_LONG_EDGE / max(w, h))
    return max(1, round(w * scale)), max(1, round(h * scale))


def _to_screen(coord) -> tuple[int, int]:
    if not isinstance(coord, (list, tuple)) or len(coord) != 2:
        raise ActionError(f"coordinate must be [x, y], got {coord!r}")
    x, y = coord
    sw, sh = screen_size()
    mw, mh = model_size()
    if not (0 <= x <= mw and 0 <= y <= mh):
        raise ActionError(f"coordinate {coord} is outside the {mw}x{mh} screenshot")
    sx = round(x * sw / mw)
    sy = round(y * sh / mh)
    # Stay 1px away from the corners so a model click never trips the failsafe.
    return min(max(sx, 1), sw - 2), min(max(sy, 1), sh - 2)


def _to_model(sx: int, sy: int) -> tuple[int, int]:
    sw, sh = screen_size()
    mw, mh = model_size()
    return round(sx * mw / sw), round(sy * mh / sh)


# --------------------------------------------------------------------------- capture

def _grab_full() -> Image.Image:
    with mss.mss() as sct:  # one instance per call: mss handles are thread-bound on Windows
        shot = sct.grab(sct.monitors[1])
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _encode(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def screenshot(show: bool = True) -> dict:
    """Full primary display, scaled to model space. Returns {'b64','w','h'}.

    show: play the overlay's reading sweep (off for the passive snapshot taken with each command).
    """
    img = _grab_full()
    if show:
        overlay.notify("scan")
        overlay.notify("caption", text="Reading the screen", kind="action")
    mw, mh = model_size()
    if img.size != (mw, mh):
        img = img.resize((mw, mh), Image.Resampling.LANCZOS)
    return {"b64": _encode(img), "w": mw, "h": mh}


def zoom(region) -> dict:
    if not isinstance(region, (list, tuple)) or len(region) != 4:
        raise ActionError("region must be [x0, y0, x1, y1]")
    x0, y0, x1, y1 = region
    if x1 <= x0 or y1 <= y0:
        raise ActionError("region must have x1 > x0 and y1 > y0")
    img = _grab_full()
    cw, ch = img.size
    mw, mh = model_size()
    box = (
        max(0, round(x0 * cw / mw)),
        max(0, round(y0 * ch / mh)),
        min(cw, round(x1 * cw / mw)),
        min(ch, round(y1 * ch / mh)),
    )
    crop = img.crop(box)
    overlay.notify("zoom", box=list(box))
    overlay.notify("caption", text="Reading this part closely", kind="action")
    scale = min(mw / crop.width, mh / crop.height)
    crop = crop.resize((max(1, round(crop.width * scale)), max(1, round(crop.height * scale))),
                       Image.Resampling.LANCZOS)
    return {"b64": _encode(crop), "w": crop.width, "h": crop.height}


# --------------------------------------------------------------------------- keys

_SUPER = "command" if IS_MAC else "win"
KEY_MAP = {
    "return": "enter", "enter": "enter", "kp_enter": "enter",
    "escape": "esc", "esc": "esc",
    "backspace": "backspace", "back_space": "backspace",
    "tab": "tab", "space": "space", "spacebar": "space",
    "delete": "delete", "del": "delete", "insert": "insert",
    "home": "home", "end": "end",
    "page_up": "pageup", "pageup": "pageup", "prior": "pageup",
    "page_down": "pagedown", "pagedown": "pagedown", "next": "pagedown",
    "up": "up", "down": "down", "left": "left", "right": "right",
    "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
    "super": _SUPER, "super_l": _SUPER, "super_r": _SUPER, "win": _SUPER, "windows": _SUPER,
    "meta": _SUPER, "cmd": "command" if IS_MAC else "win", "command": "command" if IS_MAC else "win",
    "ctrl": "ctrl", "control": "ctrl", "control_l": "ctrl", "control_r": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt", "option": "option" if IS_MAC else "alt",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift",
    "caps_lock": "capslock", "capslock": "capslock",
    "print": "printscreen", "printscreen": "printscreen", "menu": "apps",
    "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`",
    "bracketleft": "[", "bracketright": "]",
    "xf86audioraisevolume": "volumeup", "audiovolumeup": "volumeup", "volumeup": "volumeup",
    "xf86audiolowervolume": "volumedown", "audiovolumedown": "volumedown", "volumedown": "volumedown",
    "xf86audiomute": "volumemute", "audiomute": "volumemute", "volumemute": "volumemute",
    "xf86audioplay": "playpause", "audioplay": "playpause", "playpause": "playpause",
    "xf86audionext": "nexttrack", "audionext": "nexttrack", "nexttrack": "nexttrack",
    "xf86audioprev": "prevtrack", "audioprev": "prevtrack", "prevtrack": "prevtrack",
}


def _map_key(name: str) -> str:
    raw = name.strip()
    if len(raw) == 1:
        return raw.lower() if raw.isalpha() else raw
    key = KEY_MAP.get(raw.lower(), raw.lower())
    if key not in pyautogui.KEYBOARD_KEYS:
        raise ActionError(f"unknown key {name!r}")
    return key


def parse_combo(text: str) -> list[str]:
    """'ctrl+shift+t' -> ['ctrl','shift','t']; handles a literal '+' key."""
    if not text or not text.strip():
        raise ActionError("empty key")
    parts, tokens = text.split("+"), []
    for i, p in enumerate(parts):
        if p.strip():
            tokens.append(_map_key(p))
        elif i > 0 and (not tokens or tokens[-1] != "+"):
            tokens.append("+")
    if not tokens:
        tokens = ["+"]
    return tokens


class _Held:
    """Context manager that holds modifier keys (the `text` field on clicks/scroll)."""

    def __init__(self, text: str | None):
        self.keys = parse_combo(text) if text else []

    def __enter__(self):
        for k in self.keys:
            pyautogui.keyDown(k)

    def __exit__(self, *exc):
        for k in reversed(self.keys):
            pyautogui.keyUp(k)


# --------------------------------------------------------------------------- typing

def _type_text(text: str) -> None:
    if not text:
        return
    simple = len(text) <= 60 and all(32 <= ord(c) < 127 or c in "\n\t" for c in text)
    if simple:
        pyautogui.write(text, interval=0.018)  # quick, but you can watch it type
        return
    # Long or non-ASCII text: paste via the clipboard (instant, Unicode-safe), then restore it.
    try:
        previous = pyperclip.paste()
    except Exception:
        previous = None
    pyperclip.copy(text)
    pyautogui.hotkey("command" if IS_MAC else "ctrl", "v")
    time.sleep(0.15)
    if previous is not None:
        try:
            pyperclip.copy(previous)
        except Exception:
            pass


# --------------------------------------------------------------------------- dispatch

def _glide(x: int, y: int) -> None:
    """Move the pointer to (x, y) in a smooth, visible glide, marking the target on the overlay."""
    overlay.notify("aim", x=x, y=y)
    cx, cy = pyautogui.position()
    distance = math.hypot(x - cx, y - cy)
    if GLIDE <= 0 or distance < 3:
        pyautogui.moveTo(x, y)
    else:
        pyautogui.moveTo(x, y, duration=min(GLIDE, max(0.15, distance / 2600)), tween=pyautogui.easeInOutQuad)


def _click(inp: dict, button: str = "left", clicks: int = 1) -> None:
    with _Held(inp.get("text")):
        if inp.get("coordinate") is not None:
            x, y = _to_screen(inp["coordinate"])
            _glide(x, y)
        else:
            x, y = pyautogui.position()
        pyautogui.click(x=x, y=y, button=button, clicks=clicks, interval=0.06)
        overlay.notify("click", x=x, y=y)


def _scroll(inp: dict) -> None:
    direction = inp.get("scroll_direction")
    amount = int(inp.get("scroll_amount") or 3)
    if direction not in ("up", "down", "left", "right"):
        raise ActionError("scroll_direction must be up, down, left or right")
    if inp.get("coordinate") is not None:
        pyautogui.moveTo(*_to_screen(inp["coordinate"]))
    sign = 1 if direction in ("up", "left") else -1
    # On Windows the wheel unit is 1/120 of a notch.
    clicks = sign * amount * (120 if IS_WIN else 1)
    extra = None if direction in ("up", "down") else "shift"
    keys = "+".join(k for k in (inp.get("text"), extra) if k) or None
    if inp.get("coordinate") is not None:
        x, y = _to_screen(inp["coordinate"])
        _glide(x, y)
        overlay.notify("moved")
    overlay.notify("caption", text=f"Scrolling {direction}", kind="action")
    with _Held(keys):
        if IS_MAC and direction in ("left", "right"):
            pyautogui.hscroll(-sign * amount)
        else:
            pyautogui.scroll(clicks)


def execute(name: str, inp: dict) -> dict | str:
    """Run one computer action. Returns an image dict for screenshot/zoom, else text."""
    inp = inp or {}
    if name == "screenshot":
        return screenshot()
    if name == "zoom":
        return zoom(inp.get("region"))
    if name == "cursor_position":
        x, y = _to_model(*pyautogui.position())
        return f"X={x}, Y={y}"
    if name == "left_click":
        _click(inp)
    elif name == "right_click":
        _click(inp, button="right")
    elif name == "middle_click":
        _click(inp, button="middle")
    elif name == "double_click":
        _click(inp, clicks=2)
    elif name == "triple_click":
        _click(inp, clicks=3)
    elif name == "mouse_move":
        _glide(*_to_screen(inp.get("coordinate")))
        overlay.notify("moved")
    elif name == "left_click_drag":
        sx, sy = _to_screen(inp.get("start_coordinate"))
        ex, ey = _to_screen(inp.get("coordinate"))
        with _Held(inp.get("text")):
            _glide(sx, sy)
            pyautogui.mouseDown()
            overlay.notify("aim", x=ex, y=ey)
            pyautogui.moveTo(ex, ey, duration=max(0.35, GLIDE), tween=pyautogui.easeInOutQuad)
            pyautogui.mouseUp()
            overlay.notify("click", x=ex, y=ey)
    elif name == "left_mouse_down":
        pyautogui.mouseDown()
    elif name == "left_mouse_up":
        pyautogui.mouseUp()
    elif name == "scroll":
        _scroll(inp)
    elif name == "type":
        text = inp.get("text")
        if not isinstance(text, str):
            raise ActionError("type needs a text string")
        shown = " ".join(text.split())
        overlay.notify("caption", text=f"Typing “{shown[:60]}{'…' if len(shown) > 60 else ''}”", kind="action")
        _type_text(text)
    elif name == "key":
        combo = parse_combo(inp.get("text", ""))
        repeat = max(1, min(int(inp.get("repeat") or 1), 100))
        keys = " + ".join(k.capitalize() if len(k) > 1 else k.upper() for k in combo)
        overlay.notify("caption", text=f"Pressing {keys}" + (f" ×{repeat}" if repeat > 1 else ""), kind="action")
        for _ in range(repeat):
            pyautogui.hotkey(*combo) if len(combo) > 1 else pyautogui.press(combo[0])
    elif name == "hold_key":
        combo = parse_combo(inp.get("text", ""))
        duration = max(0.0, min(float(inp.get("duration") or 1), 30.0))
        for k in combo:
            pyautogui.keyDown(k)
        try:
            time.sleep(duration)
        finally:
            for k in reversed(combo):
                pyautogui.keyUp(k)
    elif name == "wait":
        time.sleep(max(0.0, min(float(inp.get("duration") or 1), 30.0)))
    else:
        raise ActionError(f"unsupported computer action {name!r}")
    return "OK"


def describe(name: str, inp: dict) -> str:
    """Short human-readable label for the UI timeline."""
    inp = inp or {}
    c = inp.get("coordinate")
    at = f" at {c[0]},{c[1]}" if isinstance(c, (list, tuple)) and len(c) == 2 else ""
    labels = {
        "screenshot": "Looking at the screen",
        "zoom": "Zooming in",
        "cursor_position": "Checking cursor",
        "left_click": f"Click{at}",
        "right_click": f"Right-click{at}",
        "middle_click": f"Middle-click{at}",
        "double_click": f"Double-click{at}",
        "triple_click": f"Triple-click{at}",
        "mouse_move": f"Move mouse{at}",
        "left_click_drag": f"Drag{at}",
        "left_mouse_down": "Mouse down",
        "left_mouse_up": "Mouse up",
        "scroll": f"Scroll {inp.get('scroll_direction', '')}{at}",
        "type": f"Type “{(inp.get('text') or '')[:40]}”",
        "key": f"Press {inp.get('text', '')}",
        "hold_key": f"Hold {inp.get('text', '')}",
        "wait": f"Wait {inp.get('duration', 1)}s",
    }
    return labels.get(name, name)
