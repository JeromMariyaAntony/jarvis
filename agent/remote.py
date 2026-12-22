"""Optional phone access: expose the local agent through a Cloudflare quick tunnel.

With JARVIS_REMOTE=true and `cloudflared` installed, the agent gets a temporary
https://<random>.trycloudflare.com address. Scanning the QR code in the JARVIS
window (Settings) opens the online UI on your phone, already paired, so you can
talk to JARVIS from anywhere and watch it work on your laptop.

Every connection still needs the pair code, which is embedded in that QR link:
treat the QR code like a password.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger("jarvis.remote")

_URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def find_cloudflared() -> str | None:
    explicit = os.getenv("JARVIS_CLOUDFLARED", "").strip()
    candidates = [
        explicit,
        shutil.which("cloudflared"),
        os.path.expandvars(r"%ProgramFiles(x86)%\cloudflared\cloudflared.exe"),
        os.path.expandvars(r"%ProgramFiles%\cloudflared\cloudflared.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\WinGet\Links\cloudflared.exe"),
    ]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


class Tunnel:
    def __init__(self, port: int, pid_file: Path):
        self.port = port
        self.pid_file = pid_file
        self.url: str | None = None
        self.proc: asyncio.subprocess.Process | None = None

    def _kill_stale(self) -> None:
        """A previous agent that was force-stopped may have left its tunnel running."""
        try:
            pid = int(self.pid_file.read_text().strip())
        except (OSError, ValueError):
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=10)
            else:
                os.kill(pid, 9)
        except Exception:  # noqa: BLE001
            pass
        self.pid_file.unlink(missing_ok=True)

    async def start(self, timeout: float = 40) -> str | None:
        exe = find_cloudflared()
        if not exe:
            log.warning("JARVIS_REMOTE is on but cloudflared isn't installed (run setup-phone.bat).")
            return None
        self._kill_stale()
        self.proc = await asyncio.create_subprocess_exec(
            exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{self.port}",
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        self.pid_file.write_text(str(self.proc.pid))
        try:
            self.url = await asyncio.wait_for(self._read_url(), timeout=timeout)
        except asyncio.TimeoutError:
            log.warning("Timed out waiting for the Cloudflare tunnel address.")
            return None
        asyncio.create_task(self._drain())
        log.info("Phone access tunnel: %s", self.url)
        return self.url

    async def _read_url(self) -> str:
        assert self.proc and self.proc.stderr
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                raise asyncio.TimeoutError
            m = _URL_RE.search(line.decode("utf-8", "replace"))
            if m:
                return m.group(0)

    async def _drain(self) -> None:
        try:
            while self.proc and self.proc.stderr and await self.proc.stderr.readline():
                pass
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        try:
            if self.proc and self.proc.returncode is None:
                self.proc.kill()
        except ProcessLookupError:
            pass
        self.pid_file.unlink(missing_ok=True)

    def phone_link(self, public_ui_url: str, token: str) -> str | None:
        if not self.url:
            return None
        agent = self.url.replace("https://", "wss://") + "/ws"
        return f"{public_ui_url.rstrip('/')}/#pair={token}&agent={quote(agent, safe='')}"


def qr_svg_data_uri(text: str) -> str | None:
    try:
        import segno
    except ImportError:
        return None
    return segno.make(text, error="m").svg_data_uri(scale=6, border=2, dark="#04070c", light="#ffffff")
