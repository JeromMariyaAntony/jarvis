"""Say "Jarvis" with the JARVIS window closed and the window opens.

While the window is open, it does all the listening. When no JARVIS window is open on this computer (a
phone doesn't count), the agent runs Windows' built-in offline speech recognizer (wake_listener.ps1) and
listens only for the name. Nothing is recorded or sent anywhere.
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.wake")

SCRIPT = Path(__file__).resolve().parent / "wake_listener.ps1"
ENABLED = os.name == "nt" and os.getenv("JARVIS_WAKE_LISTENER", "true").strip().lower() not in ("0", "false", "no", "off")
GRACE = 4.0  # seconds without a window before listening (a reload briefly disconnects it)


class WakeListener:
    def __init__(self, window_open: Callable[[], bool], open_window: Callable[[], None]) -> None:
        self.window_open = window_open
        self.open_window = open_window
        self.proc: asyncio.subprocess.Process | None = None
        self.closed_since: float | None = None
        self.retry_at = 0.0
        self.failures = 0
        self.opened_at = 0.0

    async def run(self) -> None:
        """Start and stop the listener as the JARVIS window closes and opens."""
        while True:
            await asyncio.sleep(1.5)
            now = time.monotonic()
            if self.window_open() or now - self.opened_at < 20:  # open, or opening right now
                self.closed_since = None
                self.stop()
                continue
            if self.closed_since is None:
                self.closed_since = now
            if self.proc is None and now - self.closed_since >= GRACE and now >= self.retry_at:
                await self._start()

    async def _start(self) -> None:
        try:
            self.proc = await asyncio.create_subprocess_exec(
                "powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as e:
            log.warning("Couldn't start the wake word listener: %s", e)
            self._backoff()
            return
        asyncio.create_task(self._read(self.proc))

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        async for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line == "READY":
                self.failures = 0
                log.info("JARVIS window closed: listening for \"Jarvis\" to open it.")
            elif line.startswith("WAKE") and proc is self.proc:
                log.info("Heard the wake word (%s): opening JARVIS.", line[5:])
                self.opened_at = time.monotonic()
                self.stop()
                self.open_window()
                return
        await proc.wait()
        if proc is self.proc:  # ended on its own: no microphone, or the recognizer failed
            err = (await proc.stderr.read()).decode("utf-8", "replace").strip().splitlines()
            log.warning("Wake word listener stopped: %s", err[0][:200] if err else f"exit code {proc.returncode}")
            self.proc = None
            self._backoff()

    def _backoff(self) -> None:
        self.failures += 1
        self.retry_at = time.monotonic() + min(300, 10 * 2 ** min(self.failures, 5))

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
