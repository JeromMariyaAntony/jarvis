"""Screen tools for JARVIS's Claude Code session, as a small MCP server (stdio, JSON-RPC).

Claude Code starts it through --mcp-config. Compared with running screen.py through Bash, it:
- stays loaded, so a step doesn't pay for starting Python and importing the screen libraries,
- returns screenshots inside the tool result, so looking needs no separate Read,
- runs several actions and then a fresh screenshot in a single tool call.

Tools: look (screenshot or close-up), act (a list of steps, then a screenshot), windows (open window titles).
No MCP library needed: the protocol subset used here is plain newline-delimited JSON-RPC 2.0.
"""
from __future__ import annotations

import base64
import json
import sys
import time

import pyautogui

import computer
import screen

PROTOCOL = "2025-06-18"
POINT = {"click": "left_click", "double": "double_click", "triple": "triple_click",
         "right": "right_click", "middle": "middle_click", "move": "mouse_move"}

STEP_HELP = (
    "Each step is an object with exactly one action: "
    '{"click":[x,y]} (also "double", "triple", "right", "middle", "move"), {"drag":[x1,y1,x2,y2]}, '
    '{"scroll":[x,y,"down",5]} (up/down/left/right, clicks), {"type":"text to type"}, '
    '{"key":"ctrl+l"} (any key or combo; add "repeat":N to press it N times), {"wait":1.5} (seconds), '
    '{"open":"notepad"} (launch an app, file, folder, URL or link like spotify: or ms-settings:bluetooth and bring its '
    'window to the front), {"focus":"window title"} (bring an open window to the front).'
)

TOOLS = [
    {
        "name": "look",
        "description": (
            "See the screen now (a screenshot), or a close-up of one region to read small text accurately. "
            "Coordinates everywhere are pixels in the full screenshot. Also tells you the active window and pointer position."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
                           "description": "Optional [x1, y1, x2, y2] to zoom into."},
            },
        },
    },
    {
        "name": "act",
        "description": (
            "Operate the computer: run a list of steps in order, then return a fresh screenshot of the result. "
            "Put every step you can predict into one call (for example click the search box, type, press Enter), "
            "so the user sees it happen quickly. " + STEP_HELP + " If a step fails, the rest are skipped and you get "
            "the error plus a screenshot. The user watches the pointer move, so this is visible to them."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "label": {"type": "string",
                          "description": "A few plain words on what you're doing, shown to the user as a caption, like 'Searching YouTube for lofi beats'."},
                "steps": {"type": "array", "items": {"type": "object"}, "minItems": 1, "description": STEP_HELP},
                "look_after": {"type": "boolean", "description": "Return a screenshot after the steps (default true)."},
                "settle": {"type": "number", "description": "Seconds to wait before that screenshot so the screen can update (default 0.6)."},
            },
            "required": ["steps"],
        },
    },
    {
        "name": "windows",
        "description": "List the titles of the open windows.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _numbers(value, count: int, name: str) -> list[int]:
    if not isinstance(value, list) or len(value) < count:
        raise computer.ActionError(f"{name} needs {count} numbers, like {{\"{name}\": {[0] * count}}}")
    try:
        return [int(round(float(v))) for v in value[:count]]
    except (TypeError, ValueError):
        raise computer.ActionError(f"{name} needs {count} numbers") from None


def _context() -> str:
    parts = []
    if computer.IS_WIN:
        import ctypes

        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), buf, 256)
        if buf.value:
            parts.append(f"Active window: {buf.value}.")
    x, y = computer._to_model(*pyautogui.position())
    parts.append(f"Pointer at {x},{y}.")
    return " ".join(parts)


def _image(shot: dict, name: str) -> dict:
    screen.SHOTS.mkdir(exist_ok=True)
    (screen.SHOTS / name).write_bytes(base64.b64decode(shot["b64"]))  # also shown in the JARVIS window
    return {"type": "image", "data": shot["b64"], "mimeType": "image/jpeg"}


def look(args: dict) -> list:
    region = args.get("region")
    if region:
        shot = computer.zoom(_numbers(region, 4, "region"))
        return [_image(shot, "zoom.jpg"), {"type": "text", "text": f"Close-up of {region} ({shot['w']}x{shot['h']})."}]
    shot = computer.screenshot()
    return [_image(shot, "latest.jpg"),
            {"type": "text", "text": f"Screen {shot['w']}x{shot['h']}. {_context()}"}]


def _step(step: dict) -> str:
    if not isinstance(step, dict):
        raise computer.ActionError("each step must be an object, like {\"click\": [100, 200]}")
    actions = [k for k in step if k != "repeat"]
    if len(actions) != 1:
        raise computer.ActionError(f"each step needs exactly one action, got {actions or 'none'}")
    name = actions[0]
    value = step[name]
    if name in POINT:
        x, y = _numbers(value, 2, name)
        computer.execute(POINT[name], {"coordinate": [x, y]})
        return f"{name} {x},{y}"
    if name == "drag":
        x1, y1, x2, y2 = _numbers(value, 4, name)
        computer.execute("left_click_drag", {"start_coordinate": [x1, y1], "coordinate": [x2, y2]})
        return f"drag {x1},{y1} to {x2},{y2}"
    if name == "scroll":
        if not isinstance(value, list) or len(value) < 3:
            raise computer.ActionError('scroll needs [x, y, direction] or [x, y, direction, clicks]')
        x, y = _numbers(value, 2, name)
        direction = str(value[2]).lower()
        if direction not in ("up", "down", "left", "right"):
            raise computer.ActionError("scroll direction must be up, down, left or right")
        amount = int(value[3]) if len(value) > 3 else 3
        computer.execute("scroll", {"coordinate": [x, y], "scroll_direction": direction,
                                    "scroll_amount": max(1, min(amount, 30))})
        return f"scroll {direction} {amount}"
    if name == "type":
        computer.execute("type", {"text": str(value)})
        return f"typed {len(str(value))} characters"
    if name == "key":
        computer.execute("key", {"text": str(value), "repeat": step.get("repeat", 1)})
        return f"key {value}"
    if name == "wait":
        seconds = max(0.0, min(float(value), 10.0))
        time.sleep(seconds)
        return f"waited {seconds:g}s"
    if name == "open":
        return screen.open_target(str(value))
    if name == "focus":
        return screen.focus(str(value))
    raise computer.ActionError(f"unknown action {name!r}. {STEP_HELP}")


def act(args: dict) -> tuple[list, bool]:
    steps = args.get("steps")
    if not isinstance(steps, list) or not steps:
        raise computer.ActionError("act needs a non-empty steps list")
    if args.get("label"):
        computer.overlay.notify("caption", text=str(args["label"])[:120], kind="action")
    done, error = [], None
    for i, step in enumerate(steps[:60], 1):
        try:
            done.append(_step(step))
        except pyautogui.FailSafeException:
            return [{"type": "text", "text": "EMERGENCY STOP: the user slammed the mouse into a screen corner. Stop now and "
                                             "tell the user you stopped."}], True
        except (computer.ActionError, ValueError, TypeError) as e:
            error = f"Step {i} ({json.dumps(step)[:120]}) failed: {e}"
            break
    text = "Done: " + "; ".join(done) if done else "No steps ran."
    if error:
        text += f"\n{error}"
    content: list = [{"type": "text", "text": text}]
    if args.get("look_after", True) or error:
        time.sleep(max(0.0, min(float(args.get("settle", 0.6)), 5.0)))
        shot = computer.screenshot()
        content.insert(0, _image(shot, "latest.jpg"))
        content[-1]["text"] += f"\nScreen after: {_context()}"
    return content, bool(error)


def call(name: str, args: dict) -> dict:
    try:
        if name == "look":
            return {"content": look(args)}
        if name == "act":
            content, failed = act(args)
            return {"content": content, "isError": failed}
        if name == "windows":
            titles = [t for _, t in screen._open_windows()] if computer.IS_WIN else []
            return {"content": [{"type": "text", "text": "\n".join(titles) or "No windows found."}]}
        return {"content": [{"type": "text", "text": f"Unknown tool {name}"}], "isError": True}
    except pyautogui.FailSafeException:
        return {"content": [{"type": "text", "text": "EMERGENCY STOP: the user slammed the mouse into a screen corner. "
                                                     "Stop now and tell the user you stopped."}], "isError": True}
    except (computer.ActionError, ValueError, TypeError) as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}


def main() -> None:
    out = sys.stdout.buffer
    sys.stdout = sys.stderr  # stray prints must never corrupt the protocol stream

    def send(message: dict) -> None:
        out.write((json.dumps(message) + "\n").encode("utf-8"))
        out.flush()

    while True:
        raw = sys.stdin.buffer.readline()
        if not raw:
            return
        try:
            msg = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(msg, dict) or msg.get("id") is None:
            continue  # notifications need no answer
        method, params = msg.get("method"), msg.get("params") or {}
        try:
            if method == "initialize":
                result = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                          "capabilities": {"tools": {}}, "serverInfo": {"name": "jarvis-screen", "version": "1.0"}}
            elif method == "tools/list":
                # Always loaded: JARVIS needs these on almost every turn, so don't hide them behind tool search.
                result = {"tools": [{**t, "_meta": {"anthropic/alwaysLoad": True}} for t in TOOLS]}
            elif method == "tools/call":
                result = call(str(params.get("name")), params.get("arguments") or {})
            elif method == "ping":
                result = {}
            else:
                send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": f"Unknown method {method}"}})
                continue
            send({"jsonrpc": "2.0", "id": msg["id"], "result": result})
        except Exception as e:  # keep serving; report the problem to Claude
            send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": str(e)[:500]}})


if __name__ == "__main__":
    main()
