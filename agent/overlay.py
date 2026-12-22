"""JARVIS's on-screen overlay (Windows): lets the user watch JARVIS work.

While JARVIS operates the computer, the overlay shows:
- a soft glow around the screen edges,
- a caption with the current step ("Clicking Compose", "Reading the screen") and what JARVIS says,
- a ring where it's about to click, a ripple when it clicks, and a halo on the pointer while JARVIS
  moves it,
- a sweep down the screen when JARVIS reads it, and a frame around a region it zooms into.

The overlay ignores the mouse, never takes focus and is hidden from screenshots
(WDA_EXCLUDEFROMCAPTURE), so Claude never sees it in its own screenshots.

It runs as its own process, started by the agent. Other processes send it events as small JSON UDP
datagrams to 127.0.0.1:JARVIS_OVERLAY_PORT through notify().

    python overlay.py --demo     preview the effects (they show up in screenshots in demo mode)
"""
from __future__ import annotations

import json
import math
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

PORT = int(os.getenv("JARVIS_OVERLAY_PORT", "8767"))
ENABLED = sys.platform == "win32" and os.getenv("JARVIS_OVERLAY", "true").strip().lower() not in ("0", "false", "no", "off")

_sock: socket.socket | None = None


def notify(event: str, /, **data) -> None:
    """Send an event to the overlay. Never blocks or raises; does nothing when the overlay is off."""
    global _sock
    if not ENABLED:
        return
    try:
        if _sock is None:
            _sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        payload = json.dumps({**data, "t": event}, ensure_ascii=False).encode("utf-8")
        if len(payload) < 60000:
            _sock.sendto(payload, ("127.0.0.1", PORT))
    except OSError:
        pass


def launch() -> subprocess.Popen | None:
    """Start the overlay process for this agent. It exits on its own when the agent does."""
    if not ENABLED:
        return None
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    try:
        return subprocess.Popen(
            [str(windowless if windowless.exists() else exe), str(Path(__file__).resolve()), "--parent", str(os.getpid())],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        return None


# =========================================================================== the overlay process
# Everything below only runs inside the overlay process (Windows).

CYAN = (34, 211, 238)
BLUE = (59, 130, 246)
VIOLET = (168, 85, 247)
ICE = (207, 250, 254)


def ease_in_out(t: float) -> float:
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


def _win32():
    """Load the Win32 functions the overlay needs, with exact signatures (handles are 64-bit)."""
    import ctypes
    from ctypes import wintypes as wt

    class W:  # namespace
        pass

    W.ctypes, W.wt = ctypes, wt
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32")
    kernel32 = ctypes.WinDLL("kernel32")
    W.user32, W.gdi32, W.kernel32 = user32, gdi32, kernel32
    W.LRESULT = ctypes.c_ssize_t
    W.WNDPROC = ctypes.WINFUNCTYPE(W.LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", W.WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                    ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

    W.WNDCLASSEXW, W.BLENDFUNCTION, W.BITMAPINFOHEADER, W.BITMAPINFO = WNDCLASSEXW, BLENDFUNCTION, BITMAPINFOHEADER, BITMAPINFO
    P = ctypes.POINTER
    sigs = [
        (user32.DefWindowProcW, [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], W.LRESULT),
        (user32.RegisterClassExW, [P(WNDCLASSEXW)], wt.ATOM),
        (user32.CreateWindowExW, [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID], wt.HWND),
        (user32.UpdateLayeredWindow, [wt.HWND, wt.HDC, P(wt.POINT), P(wt.SIZE), wt.HDC, P(wt.POINT), wt.COLORREF,
                                      P(BLENDFUNCTION), wt.DWORD], wt.BOOL),
        (user32.SetWindowPos, [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT], wt.BOOL),
        (user32.ShowWindow, [wt.HWND, ctypes.c_int], wt.BOOL),
        (user32.GetDC, [wt.HWND], wt.HDC),
        (user32.SetWindowDisplayAffinity, [wt.HWND, wt.DWORD], wt.BOOL),
        (user32.PeekMessageW, [P(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT], wt.BOOL),
        (user32.TranslateMessage, [P(wt.MSG)], wt.BOOL),
        (user32.DispatchMessageW, [P(wt.MSG)], W.LRESULT),
        (user32.GetCursorPos, [P(wt.POINT)], wt.BOOL),
        (user32.GetForegroundWindow, [], wt.HWND),
        (user32.GetWindowTextW, [wt.HWND, wt.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32.SystemParametersInfoW, [wt.UINT, wt.UINT, wt.LPVOID, wt.UINT], wt.BOOL),
        (user32.GetSystemMetrics, [ctypes.c_int], ctypes.c_int),
        (gdi32.CreateCompatibleDC, [wt.HDC], wt.HDC),
        (gdi32.CreateDIBSection, [wt.HDC, P(BITMAPINFO), wt.UINT, P(ctypes.c_void_p), wt.HANDLE, wt.DWORD], wt.HBITMAP),
        (gdi32.SelectObject, [wt.HDC, wt.HGDIOBJ], wt.HGDIOBJ),
        (gdi32.DeleteObject, [wt.HGDIOBJ], wt.BOOL),
        (kernel32.OpenProcess, [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
        (kernel32.WaitForSingleObject, [wt.HANDLE, wt.DWORD], wt.DWORD),
        (kernel32.GetModuleHandleW, [wt.LPCWSTR], wt.HMODULE),
    ]
    for fn, args, res in sigs:
        fn.argtypes, fn.restype = args, res
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels, like computer.py
    except Exception:
        user32.SetProcessDPIAware()
    try:
        W.dpi = user32.GetDpiForSystem()
    except Exception:
        W.dpi = 96
    return W


W = None  # set by serve()
EX_STYLE = 0x00080000 | 0x00000020 | 0x00000008 | 0x00000080 | 0x08000000  # layered, click-through, topmost, toolwindow, no-activate
WS_POPUP = 0x80000000
HWND_TOPMOST = -1
SWP_FLAGS = 0x0001 | 0x0002 | 0x0010  # no size, no move, no activate
ULW_ALPHA = 2
CLASS_NAME = "JarvisOverlay"


class Layer:
    """One click-through, always-on-top window showing a per-pixel-alpha image."""

    def __init__(self, title: str) -> None:
        self.hwnd = W.user32.CreateWindowExW(EX_STYLE, CLASS_NAME, title, WS_POPUP, 0, 0, 1, 1, None, None, W.hinst, None)
        if not self.hwnd:
            raise OSError(f"CreateWindowEx failed ({W.ctypes.get_last_error()})")
        if not W.show_in_screenshots:
            W.user32.SetWindowDisplayAffinity(self.hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE: hidden from screenshots
        self.mem = W.gdi32.CreateCompatibleDC(W.screen_dc)
        self.bmp = None
        self.bits = W.ctypes.c_void_p()
        self.size = (0, 0)
        self.pos = (0, 0)
        self.alpha = 255
        self.visible = False
        self.key = None  # identifies the image currently shown

    def set_image(self, data: bytes, size: tuple[int, int], key=None) -> None:
        """data: premultiplied BGRA bytes (see bgra())."""
        if key is not None and key == self.key:
            return
        if size != self.size:
            bmi = W.BITMAPINFO()
            h = bmi.bmiHeader
            h.biSize = W.ctypes.sizeof(W.BITMAPINFOHEADER)
            h.biWidth, h.biHeight, h.biPlanes, h.biBitCount, h.biCompression = size[0], -size[1], 1, 32, 0
            bits = W.ctypes.c_void_p()
            bmp = W.gdi32.CreateDIBSection(self.mem, W.ctypes.byref(bmi), 0, W.ctypes.byref(bits), None, 0)
            W.gdi32.SelectObject(self.mem, bmp)
            if self.bmp:
                W.gdi32.DeleteObject(self.bmp)
            self.bmp, self.bits, self.size = bmp, bits, size
        W.ctypes.memmove(self.bits, data, size[0] * size[1] * 4)
        self.key = key
        self._update(with_image=True)

    def place(self, x: float | None = None, y: float | None = None, alpha: float | None = None) -> None:
        pos = (round(x), round(y)) if x is not None else self.pos
        a = max(0, min(255, round(alpha * 255))) if alpha is not None else self.alpha
        if pos == self.pos and a == self.alpha and self.visible:
            return
        self.pos, self.alpha = pos, a
        if a == 0:
            self.hide()
            return
        self._update(with_image=False)

    def _update(self, with_image: bool) -> None:
        ct = W.ctypes
        pt = W.wt.POINT(*self.pos)
        blend = W.BLENDFUNCTION(0, 0, self.alpha, 1)
        if with_image:
            size, src = W.wt.SIZE(*self.size), W.wt.POINT(0, 0)
            W.user32.UpdateLayeredWindow(self.hwnd, W.screen_dc, ct.byref(pt), ct.byref(size), self.mem, ct.byref(src),
                                         0, ct.byref(blend), ULW_ALPHA)
        else:  # same picture: only move it or change its opacity
            W.user32.UpdateLayeredWindow(self.hwnd, None, ct.byref(pt), None, None, None, 0, ct.byref(blend), ULW_ALPHA)
        if not self.visible and self.alpha > 0 and self.size != (0, 0):
            W.user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            W.user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS)
            self.visible = True

    def hide(self) -> None:
        if self.visible:
            W.user32.ShowWindow(self.hwnd, 0)
            self.visible = False

    def raise_top(self) -> None:
        if self.visible:
            W.user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_FLAGS)


def bgra(img) -> bytes:
    """PIL RGBA image -> premultiplied BGRA bytes for UpdateLayeredWindow."""
    return img.convert("RGBa").tobytes("raw", "BGRa")


class Fader:
    """A value that eases toward 0 or 1."""

    def __init__(self, up: float = 0.18, down: float = 0.3) -> None:
        self.value, self.target, self.up, self.down, self.t = 0.0, 0.0, up, down, time.monotonic()

    def step(self, now: float) -> float:
        dt, self.t = now - self.t, now
        if self.value < self.target:
            self.value = min(self.target, self.value + dt / self.up)
        elif self.value > self.target:
            self.value = max(self.target, self.value - dt / self.down)
        return self.value

    @property
    def moving(self) -> bool:
        return self.value != self.target


FAST, SLOW = 1 / 60, 0.1


# --------------------------------------------------------------------------- effects

class Glow:
    """Soft glow around the screen edges while JARVIS is in control."""

    def __init__(self, ov: "Overlay") -> None:
        from PIL import Image, ImageDraw

        w, h, t = ov.W, ov.H, max(10, round(22 * ov.s))
        mask = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(mask)
        for i in range(t):
            d.rectangle([i, i, w - 1 - i, h - 1 - i], outline=round(235 * (1 - i / t) ** 2.2))
        stops = Image.new("RGB", (4, 1))
        for i, c in enumerate((CYAN, BLUE, VIOLET, CYAN)):
            stops.putpixel((i, 0), c)
        full = stops.resize((w, h), Image.Resampling.BILINEAR)
        full.putalpha(mask)
        self.layers = []
        for x0, y0, x1, y1 in ((0, 0, w, t), (0, h - t, w, h), (0, t, t, h - t), (w - t, t, w, h - t)):
            lay = Layer("JARVIS glow")
            lay.pos = (x0, y0)
            lay.alpha = 0
            part = full.crop((x0, y0, x1, y1))
            lay.set_image(bgra(part), part.size)
            lay.hide()
            self.layers.append(lay)
        self.fade = Fader(up=0.35, down=0.7)

    def tick(self, now: float) -> float | None:
        v = self.fade.step(now)
        if v <= 0:
            for lay in self.layers:
                lay.hide()
            return None
        a = v * (0.72 + 0.28 * math.sin(now * 2 * math.pi * 0.7))
        for lay in self.layers:
            lay.place(alpha=a)
        return FAST


class Caption:
    """A caption pill near the bottom of the screen: the current step, or what JARVIS is saying."""

    STYLES = {  # kind: (dot color or None, text color)
        "action": (CYAN, (226, 247, 255)),
        "say": (None, (255, 255, 255)),
        "user": (VIOLET, (233, 222, 255)),
        "error": ((248, 113, 113), (254, 226, 226)),
        "info": (CYAN, (226, 247, 255)),
    }

    def __init__(self, ov: "Overlay") -> None:
        from PIL import ImageFont

        self.ov = ov
        self.layer = Layer("JARVIS caption")
        size = round(15.5 * ov.s)
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        self.font = None
        for name in ("seguisb.ttf", "segoeui.ttf", "arial.ttf"):
            try:
                self.font = ImageFont.truetype(str(fonts / name), size)
                break
            except OSError:
                continue
        if self.font is None:
            self.font = ImageFont.load_default()
        self.maxw = round(min(ov.W * 0.62, 820 * ov.s))
        self.queue: list[str] = []
        self.current: tuple[str, str] | None = None
        self.until = 0.0
        self.fade = Fader(up=0.12, down=0.25)

    def _lines(self, text: str) -> list[str]:
        lines, cur = [], ""
        for word in text.split():
            trial = f"{cur} {word}".strip()
            if not cur or self.font.getlength(trial) <= self.maxw:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        return lines

    def _chunks(self, text: str) -> list[str]:
        """Split long speech into two-line subtitles."""
        lines = self._lines(text)
        return [" ".join(lines[i:i + 2]) for i in range(0, len(lines), 2)] or [""]

    def _render(self, text: str, kind: str) -> None:
        from PIL import Image, ImageDraw

        s = self.ov.s
        dot, color = self.STYLES.get(kind, self.STYLES["info"])
        lines = self._lines(text)[:2]
        if len(self._lines(text)) > 2:  # only for non-speech captions: shorten the second line
            while lines[1] and self.font.getlength(lines[1] + "…") > self.maxw:
                lines[1] = lines[1][:-1]
            lines[1] = lines[1].rstrip() + "…"
        line_h = round(self.font.size * 1.38)
        pad_x, pad_y = round(20 * s), round(10 * s)
        dot_w = round(20 * s) if dot else 0
        tw = max(self.font.getlength(line) for line in lines)
        w = round(tw + 2 * pad_x + dot_w)
        h = round(line_h * len(lines) + 2 * pad_y)
        k = 3  # draw the pill at 3x and scale down for smooth edges
        big = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        radius = (h * k) // 2 if len(lines) == 1 else round(18 * s * k)
        d.rounded_rectangle([0, 0, w * k - 1, h * k - 1], radius=radius, fill=(8, 13, 24, 226),
                            outline=(*CYAN, 120), width=max(2, round(1.2 * s * k)))
        if dot:
            cx, cy, r = (pad_x + 4 * s) * k, (pad_y + line_h / 2) * k, 4.2 * s * k
            d.ellipse([cx - 2.2 * r, cy - 2.2 * r, cx + 2.2 * r, cy + 2.2 * r], fill=(*dot, 55))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*dot, 255))
        img = big.resize((w, h), Image.Resampling.LANCZOS)
        d = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            d.text((pad_x + dot_w, pad_y + i * line_h + line_h / 2), line, font=self.font, fill=(*color, 255), anchor="lm")
        x = self.ov.work[0] + (self.ov.work[2] - self.ov.work[0] - w) / 2
        y = self.ov.work[3] - h - round(28 * s)
        self.layer.pos = (round(x), round(y))
        self.layer.alpha = max(1, round(self.fade.value * 255))
        self.layer.set_image(bgra(img), img.size)

    def show(self, text: str, kind: str, now: float) -> None:
        text = " ".join(str(text).split())
        if not text:
            return
        if kind in ("say", "user") and self.ov.hud_in_front():
            return  # the JARVIS window already shows the conversation
        if kind == "say":
            chunks = self._chunks(text)
            self.queue = chunks[1:]
            self._set(chunks[0], kind, now)
        else:
            self.queue = []
            self._set(text[:240], kind, now)

    def _set(self, text: str, kind: str, now: float) -> None:
        hold = {"action": 30.0, "user": 4.0, "error": 7.0, "info": 3.0}.get(kind)
        if hold is None:  # speech: about as long as it takes to say
            hold = min(12.0, max(2.2, len(text) / 14))
        if self.current != (text, kind):
            self._render(text, kind)
            self.current = (text, kind)
        self.until = now + hold
        self.fade.target = 1.0

    def settle(self, now: float) -> None:
        """The task ended: step captions go away soon; speech subtitles play out."""
        if self.current and self.current[1] == "action":
            self.until = min(self.until, now + 1.8)

    def tick(self, now: float) -> float | None:
        if self.current and now >= self.until:
            if self.queue:
                self._set(self.queue.pop(0), "say", now)
            else:
                self.fade.target = 0.0
        v = self.fade.step(now)
        if v <= 0:
            self.layer.hide()
            self.current = None
            return None
        self.layer.place(alpha=v)
        return FAST if self.fade.moving else SLOW


class Ring:
    """Marks where JARVIS is about to click, then ripples when it clicks."""

    AIM, RIPPLE = 0.3, 0.55

    def __init__(self, ov: "Overlay") -> None:
        self.s = ov.s
        self.size = round(150 * ov.s) // 2 * 2
        self.layer = Layer("JARVIS target")
        n_aim, n_rip = 18, 32
        self.aim_frames = [self._draw(40 - 25 * ease_out(i / (n_aim - 1)), ease_out(i / (n_aim - 1)), 0, ticks=True)
                           for i in range(n_aim)]
        self.hold_frame = self.aim_frames[-1]
        self.ripple_frames = []
        for i in range(n_rip):
            p = i / (n_rip - 1)
            self.ripple_frames.append(self._draw(15 + 40 * ease_out(p), 1 - p, max(0.0, 1 - 2.2 * p), ticks=False))
        self.phase: str | None = None
        self.t0 = 0.0
        self.frame = None

    def _draw(self, radius: float, alpha: float, dot: float, ticks: bool) -> bytes:
        from PIL import Image, ImageDraw, ImageFilter

        s, k = self.s, 2
        n = self.size * k
        c = n / 2
        img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        r, w = radius * s * k, 2.6 * s * k
        d = ImageDraw.Draw(img)
        d.ellipse([c - r - w, c - r - w, c + r + w, c + r + w], outline=(*CYAN, round(150 * alpha)), width=round(w * 3))
        img = img.filter(ImageFilter.GaussianBlur(5 * s * k))
        d = ImageDraw.Draw(img)
        o = w * 0.9
        d.ellipse([c - r - o, c - r - o, c + r + o, c + r + o], outline=(8, 47, 73, round(170 * alpha)), width=max(2, round(w * 2.6)))
        d.ellipse([c - r, c - r, c + r, c + r], outline=(*ICE, round(255 * alpha)), width=max(2, round(w)))
        if ticks:
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                a, b = r + 5 * s * k, r + 12 * s * k
                d.line([c + dx * a, c + dy * a, c + dx * b, c + dy * b], fill=(8, 47, 73, round(170 * alpha)), width=max(3, round(w * 2.6)))
                d.line([c + dx * a, c + dy * a, c + dx * b, c + dy * b], fill=(*ICE, round(240 * alpha)), width=max(2, round(w)))
        if dot:
            q = 5 * s * k
            d.ellipse([c - q - w, c - q - w, c + q + w, c + q + w], fill=(8, 47, 73, round(170 * dot)))
            d.ellipse([c - q, c - q, c + q, c + q], fill=(255, 255, 255, round(240 * dot)))
        return bgra(img.resize((self.size, self.size), Image.Resampling.LANCZOS))

    def aim(self, x: int, y: int, now: float) -> None:
        self.layer.pos = (x - self.size // 2, y - self.size // 2)
        self.phase, self.t0 = "aim", now

    def click(self, x: int, y: int, now: float) -> None:
        self.layer.pos = (x - self.size // 2, y - self.size // 2)
        self.phase, self.t0 = "ripple", now

    def release(self, now: float) -> None:
        if self.phase in ("aim", "hold"):
            self.phase, self.t0 = "ripple", now

    def tick(self, now: float) -> float | None:
        if self.phase is None:
            return None
        el = now - self.t0
        if self.phase == "aim":
            i = int(el / self.AIM * len(self.aim_frames))
            frame = self.aim_frames[min(i, len(self.aim_frames) - 1)]
            if i >= len(self.aim_frames):
                self.phase = "hold"
        elif self.phase == "hold":
            frame = self.hold_frame
            if el > 6:  # never clicked (a plain move): let it go
                self.release(now)
        else:
            i = int(el / self.RIPPLE * len(self.ripple_frames))
            if i >= len(self.ripple_frames):
                self.phase = None
                self.layer.hide()
                self.layer.key = None
                return None
            frame = self.ripple_frames[i]
        self.layer.alpha = 255
        self.layer.set_image(frame, (self.size, self.size), key=id(frame))
        return FAST


class Halo:
    """A glow around the pointer while JARVIS is moving it."""

    def __init__(self, ov: "Overlay") -> None:
        from PIL import Image, ImageDraw, ImageFilter

        s, k = ov.s, 2
        self.size = round(64 * s) // 2 * 2
        n = self.size * k
        c = n / 2
        img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        r = 15 * s * k
        d.ellipse([c - r, c - r, c + r, c + r], fill=(*CYAN, 70))
        img = img.filter(ImageFilter.GaussianBlur(7 * s * k))
        d = ImageDraw.Draw(img)
        r = 12 * s * k
        d.ellipse([c - r - 2 * s * k, c - r - 2 * s * k, c + r + 2 * s * k, c + r + 2 * s * k], outline=(8, 47, 73, 140), width=max(2, round(4 * s * k)))
        d.ellipse([c - r, c - r, c + r, c + r], outline=(*ICE, 220), width=max(2, round(2 * s * k)))
        img = img.resize((self.size, self.size), Image.Resampling.LANCZOS)
        self.layer = Layer("JARVIS pointer")
        self.layer.alpha = 0
        self.layer.set_image(bgra(img), img.size)
        self.layer.hide()
        self.until = 0.0
        self.fade = Fader(up=0.12, down=0.35)

    def engage(self, now: float, seconds: float) -> None:
        self.until = now + seconds

    def tick(self, now: float) -> float | None:
        self.fade.target = 1.0 if now < self.until else 0.0
        v = self.fade.step(now)
        if v <= 0:
            self.layer.hide()
            return None
        pt = W.wt.POINT()
        W.user32.GetCursorPos(W.ctypes.byref(pt))
        self.layer.place(pt.x - self.size / 2, pt.y - self.size / 2, v)
        return FAST


class Sweep:
    """A scan line that sweeps down the screen while JARVIS reads it."""

    DURATION = 0.8

    def __init__(self, ov: "Overlay") -> None:
        from PIL import Image

        self.ov = ov
        w, bh = ov.W, max(60, round(150 * ov.s))
        line = max(2, round(2.5 * ov.s))
        mask = Image.new("L", (1, bh), 0)
        for y in range(bh):
            p = y / (bh - 1)
            mask.putpixel((0, y), round(70 * p ** 2.4))
        for y in range(bh - line, bh):
            mask.putpixel((0, y), 255)
        for i, y in enumerate(range(bh - line - 1, bh - line - 1 - round(5 * ov.s), -1)):
            mask.putpixel((0, y), max(mask.getpixel((0, y)), round(200 * (1 - (i + 1) / (5 * ov.s + 1)))))
        mask = mask.resize((w, bh))
        stops = Image.new("RGB", (4, 1))
        for i, c in enumerate((VIOLET, CYAN, CYAN, BLUE)):
            stops.putpixel((i, 0), c)
        img = stops.resize((w, bh), Image.Resampling.BILINEAR)
        img.putalpha(mask)
        self.bh = bh
        self.layer = Layer("JARVIS scan")
        self.layer.alpha = 0
        self.layer.set_image(bgra(img), img.size)
        self.layer.hide()
        self.t0: float | None = None

    def start(self, now: float) -> None:
        self.t0 = now

    def tick(self, now: float) -> float | None:
        if self.t0 is None:
            return None
        p = (now - self.t0) / self.DURATION
        if p >= 1:
            self.t0 = None
            self.layer.hide()
            return None
        y = -self.bh + ease_in_out(p) * (self.ov.H + self.bh)
        alpha = min(1.0, p / 0.12, (1 - p) / 0.12)
        self.layer.place(0, y, alpha)
        return FAST


class Frame:
    """Corner brackets around a region JARVIS zooms into."""

    def __init__(self, ov: "Overlay") -> None:
        self.ov = ov
        self.layer = Layer("JARVIS focus")
        self.t0: float | None = None

    def show(self, box: list[int], now: float) -> None:
        from PIL import Image, ImageDraw, ImageFilter

        s = self.ov.s
        x0, y0, x1, y1 = box
        pad = round(14 * s)
        w, h = max(8, x1 - x0) + 2 * pad, max(8, y1 - y0) + 2 * pad
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rectangle([pad, pad, w - pad, h - pad], fill=(*CYAN, 22))
        arm, lw = round(min(w, h, 90 * s) * 0.3), max(2, round(3 * s))
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        g = ImageDraw.Draw(glow)
        for draw, color in ((g, (*CYAN, 200)), (d, (*ICE, 255))):
            for cx, cy, sx, sy in ((pad, pad, 1, 1), (w - pad, pad, -1, 1), (pad, h - pad, 1, -1), (w - pad, h - pad, -1, -1)):
                draw.line([cx, cy, cx + sx * arm, cy], fill=color, width=lw * (3 if draw is g else 1))
                draw.line([cx, cy, cx, cy + sy * arm], fill=color, width=lw * (3 if draw is g else 1))
        img = Image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(5 * s)), img)
        self.layer.pos = (x0 - pad, y0 - pad)
        self.layer.alpha = 1
        self.layer.set_image(bgra(img), img.size)
        self.t0 = now

    def tick(self, now: float) -> float | None:
        if self.t0 is None:
            return None
        el = now - self.t0
        if el >= 2.2:
            self.t0 = None
            self.layer.hide()
            return None
        self.layer.place(alpha=min(1.0, el / 0.15, (2.2 - el) / 0.35))
        return FAST


# --------------------------------------------------------------------------- the scene

class Overlay:
    def __init__(self) -> None:
        u = W.user32
        self.W, self.H = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
        self.s = max(1.0, W.dpi / 96)
        rect = W.wt.RECT()
        if u.SystemParametersInfoW(0x30, 0, W.ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            self.work = (rect.left, rect.top, rect.right, rect.bottom)
        else:
            self.work = (0, 0, self.W, self.H)
        self.glow = Glow(self)
        self.caption = Caption(self)
        self.sweep = Sweep(self)
        self.frame = Frame(self)
        self.halo = Halo(self)
        self.ring = Ring(self)
        self.effects = [self.glow, self.sweep, self.frame, self.caption, self.halo, self.ring]
        self.last_raise = 0.0

    def hud_in_front(self) -> bool:
        buf = W.ctypes.create_unicode_buffer(64)
        W.user32.GetWindowTextW(W.user32.GetForegroundWindow(), buf, 64)
        return buf.value.strip() == "JARVIS"

    def handle(self, ev: dict, now: float) -> None:
        t = ev.get("t")
        if t == "state":
            state = ev.get("state")
            if state == "acting":
                self.glow.fade.target = 1.0
            elif state == "idle":
                self.glow.fade.target = 0.0
                self.caption.settle(now)
        elif t == "caption":
            self.caption.show(ev.get("text", ""), ev.get("kind", "info"), now)
        elif t == "aim":
            self.ring.aim(int(ev["x"]), int(ev["y"]), now)
            self.halo.engage(now, 8)
        elif t == "click":
            self.ring.click(int(ev["x"]), int(ev["y"]), now)
            self.halo.engage(now, 0.9)
        elif t == "moved":
            self.ring.release(now)
            self.halo.engage(now, 0.9)
        elif t == "scan":
            self.sweep.start(now)
        elif t == "zoom":
            box = ev.get("box")
            if isinstance(box, list) and len(box) == 4:
                self.frame.show([int(v) for v in box], now)
        elif t == "quit":
            raise SystemExit(0)

    def tick(self, now: float) -> float:
        wait = 0.25
        for fx in self.effects:
            nxt = fx.tick(now)
            if nxt is not None:
                wait = min(wait, nxt)
        if now - self.last_raise > 2 and self.glow.fade.value > 0:
            self.last_raise = now  # stay above windows that became topmost since
            for fx in self.effects:
                for lay in getattr(fx, "layers", None) or [fx.layer]:
                    lay.raise_top()
        return wait


def serve(parent: int | None, demo: bool = False) -> None:
    global W
    import ctypes
    import select

    W = _win32()
    W.show_in_screenshots = demo or os.getenv("JARVIS_OVERLAY_IN_SCREENSHOTS", "").lower() in ("1", "true", "yes")
    W.hinst = W.kernel32.GetModuleHandleW(None)
    W.screen_dc = W.user32.GetDC(None)

    def wndproc(hwnd, msg, wparam, lparam):
        return W.user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    W.proc = W.WNDPROC(wndproc)  # keep a reference for the life of the process
    wc = W.WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(W.WNDCLASSEXW)
    wc.lpfnWndProc = W.proc
    wc.hInstance = W.hinst
    wc.lpszClassName = CLASS_NAME
    W.user32.RegisterClassExW(ctypes.byref(wc))

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(50):  # an overlay from a previous run may still be shutting down
        try:
            sock.bind(("127.0.0.1", PORT))
            break
        except OSError:
            time.sleep(0.2)
    else:
        return  # another overlay owns the port
    sock.setblocking(False)

    parent_handle = W.kernel32.OpenProcess(0x00100000, False, parent) if parent else None  # SYNCHRONIZE
    ov = Overlay()
    msg = W.wt.MSG()
    script = _demo_script(ov) if demo else []
    started = time.monotonic()
    wait = 0.0
    while True:
        select.select([sock], [], [], wait)
        while W.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            W.user32.TranslateMessage(ctypes.byref(msg))
            W.user32.DispatchMessageW(ctypes.byref(msg))
        now = time.monotonic()
        while True:
            try:
                data = sock.recv(65536)
            except (BlockingIOError, ConnectionResetError):
                break
            try:
                ev = json.loads(data.decode("utf-8"))
                if isinstance(ev, dict):
                    ov.handle(ev, now)
            except (ValueError, KeyError, TypeError):
                pass
        while script and now - started >= script[0][0]:
            ov.handle(script.pop(0)[1], now)
        if demo and not script and now - started > 3:
            ov.handle({"t": "quit"}, now)
        if parent_handle and W.kernel32.WaitForSingleObject(parent_handle, 0) == 0:
            return  # the agent is gone
        wait = ov.tick(now)


def _demo_script(ov: Overlay) -> list:
    """A preview of every effect, timed in seconds from the start."""
    cx, cy = ov.W // 2, ov.H // 2
    steps = [
        (0.2, {"t": "state", "state": "acting"}),
        (0.3, {"t": "caption", "text": "Reading the screen", "kind": "action"}),
        (0.4, {"t": "scan"}),
        (1.6, {"t": "caption", "text": "Clicking the search box", "kind": "action"}),
        (1.7, {"t": "aim", "x": cx, "y": cy}),
        (2.4, {"t": "click", "x": cx, "y": cy}),
        (3.0, {"t": "caption", "text": "Typing “lofi beats”", "kind": "action"}),
        (4.0, {"t": "zoom", "box": [cx - 300, cy - 120, cx + 300, cy + 120]}),
        (4.1, {"t": "caption", "text": "Reading this part closely", "kind": "action"}),
        (6.2, {"t": "state", "state": "idle"}),
        (6.3, {"t": "caption", "kind": "say",
               "text": "Done. Lofi beats is playing on YouTube, and I turned the volume down a little for you."}),
    ]
    return [(at + 0.5, ev) for at, ev in steps]


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("The overlay is only available on Windows.")
    args = sys.argv[1:]
    parent_pid = int(args[args.index("--parent") + 1]) if "--parent" in args else None
    try:
        serve(parent_pid, demo="--demo" in args)
    except SystemExit:
        pass
    except Exception:
        import traceback

        (Path(__file__).resolve().parent / "overlay.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
