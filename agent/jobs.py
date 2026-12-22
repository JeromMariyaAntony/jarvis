"""Background Claude Code jobs.

Big coding and project tasks ("build me a portfolio site", "fix the failing tests in
my-app") are handed to Claude Code running headless (`claude -p`). Jobs run in the
background so JARVIS stays free for other voice commands, and JARVIS announces the
result when a job finishes.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

log = logging.getLogger("jarvis.jobs")

CLAUDE_BIN = os.getenv("JARVIS_CLAUDE_BIN", "").strip() or shutil.which("claude")
PERMISSION_MODE = os.getenv("JARVIS_CLAUDE_CODE_PERMISSION_MODE", "auto").strip() or "auto"
WORKSPACE = Path(os.getenv("JARVIS_WORKSPACE", "").strip() or (Path.home() / "JarvisProjects")).expanduser()
TIMEOUT_MINUTES = float(os.getenv("JARVIS_CLAUDE_CODE_TIMEOUT_MINUTES", "45"))

JOB_PREAMBLE = (
    "You were started by JARVIS, the user's voice assistant, to do the task below on their behalf. "
    "Work autonomously in the current directory and finish the task end to end. "
    "When you are done, reply with a 2-3 sentence plain-text summary of what you did and where the "
    "results are (no markdown, no code): it will be read aloud to the user.\n\nTask: "
)

TOOL_DEFS = [
    {
        "name": "claude_code",
        "description": (
            "Hand a coding or multi-step project task to Claude Code, which runs in the background on this "
            "computer with full file and terminal access (it can create projects, write and edit code, run "
            "commands and tests, use git). Use it for building apps or websites, writing scripts, fixing bugs, "
            "refactoring, analysing a codebase, or producing files. Describe the task completely, as the user "
            "won't be asked follow-up questions. Returns immediately with a job id; the user hears the result "
            "when the job finishes."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "task": {"type": "string", "description": "Complete, self-contained description of the work."},
                "directory": {
                    "type": "string",
                    "description": (
                        "Folder to work in: an absolute path for an existing project, or a short folder name to "
                        f"create under {WORKSPACE} for new work."
                    ),
                },
            },
            "required": ["task"],
            "additionalProperties": False,
        },
    },
    {
        "name": "claude_code_jobs",
        "description": "List background Claude Code jobs with their status and results, or cancel one.",
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "cancel"]},
                "job_id": {"type": "integer", "description": "Required for cancel."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class Job:
    id: int
    task: str
    directory: str
    started: float = field(default_factory=time.time)
    status: str = "running"  # running | done | failed | cancelled
    result: str = ""
    cost_usd: float | None = None
    finished: float | None = None
    reported: bool = False
    proc: asyncio.subprocess.Process | None = None
    runner: asyncio.Task | None = None

    def elapsed(self) -> str:
        secs = int((self.finished or time.time()) - self.started)
        return f"{secs // 60}m {secs % 60}s" if secs >= 60 else f"{secs}s"

    def summary(self, limit: int = 600) -> str:
        text = " ".join(self.result.split())
        return text if len(text) <= limit else text[:limit] + "…"


class JobManager:
    def __init__(self, notify: Callable[[Job], Awaitable[None]]):
        self.jobs: dict[int, Job] = {}
        self._ids = itertools.count(1)
        self.notify = notify

    @property
    def available(self) -> bool:
        return bool(CLAUDE_BIN)

    def _resolve_dir(self, directory: str | None) -> Path:
        if directory and directory.strip():
            p = Path(os.path.expandvars(directory.strip())).expanduser()
            if not p.is_absolute():
                p = WORKSPACE / p
        else:
            p = WORKSPACE / time.strftime("task-%Y%m%d-%H%M%S")
        p.mkdir(parents=True, exist_ok=True)
        return p.resolve()

    def start(self, task: str, directory: str | None = None) -> Job:
        if not self.available:
            raise RuntimeError("Claude Code (the `claude` CLI) isn't installed on this computer.")
        job = Job(id=next(self._ids), task=task, directory=str(self._resolve_dir(directory)))
        self.jobs[job.id] = job
        job.runner = asyncio.create_task(self._run(job))
        log.info("Job %s started in %s: %s", job.id, job.directory, task[:120])
        return job

    async def _run(self, job: Job) -> None:
        args = [CLAUDE_BIN, "-p", JOB_PREAMBLE + job.task, "--output-format", "json",
                "--permission-mode", PERMISSION_MODE]
        try:
            job.proc = await asyncio.create_subprocess_exec(
                *args, cwd=job.directory, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(job.proc.communicate(), timeout=TIMEOUT_MINUTES * 60)
            data = _parse_json(out.decode("utf-8", "replace"))
            if data:
                job.result = str(data.get("result") or "").strip() or "Finished, with no summary."
                job.cost_usd = data.get("total_cost_usd")
                job.status = "failed" if data.get("is_error") else "done"
            else:
                job.status = "failed" if job.proc.returncode else "done"
                job.result = (err.decode("utf-8", "replace") or out.decode("utf-8", "replace")).strip()[-1500:]
        except asyncio.TimeoutError:
            _kill(job.proc)
            job.status, job.result = "failed", f"Timed out after {TIMEOUT_MINUTES:g} minutes."
        except asyncio.CancelledError:
            _kill(job.proc)
            job.status, job.result = "cancelled", "Cancelled."
            job.finished = time.time()
            return
        except Exception as e:  # noqa: BLE001
            job.status, job.result = "failed", f"Couldn't run Claude Code: {e}"
        job.finished = time.time()
        log.info("Job %s %s after %s", job.id, job.status, job.elapsed())
        try:
            await self.notify(job)
        except Exception:  # noqa: BLE001
            log.exception("Job notification failed")

    def cancel(self, job_id: int) -> str:
        job = self.jobs.get(job_id)
        if not job:
            return f"There is no job {job_id}."
        if job.status != "running":
            return f"Job {job_id} already {job.status}."
        if job.runner:
            job.runner.cancel()
        return f"Cancelled job {job_id}."

    def describe(self) -> str:
        if not self.jobs:
            return "No Claude Code jobs yet."
        lines = []
        for j in self.jobs.values():
            line = f"Job {j.id} [{j.status}, {j.elapsed()}] in {j.directory}: {j.task[:160]}"
            if j.status != "running" and j.result:
                line += f"\n  Result: {j.summary(800)}"
            lines.append(line)
        return "\n".join(lines)

    def take_unreported(self) -> list[Job]:
        out = [j for j in self.jobs.values() if j.status in ("done", "failed") and not j.reported]
        for j in out:
            j.reported = True
        return out


def _parse_json(text: str) -> dict | None:
    text = text.strip()
    if not text:
        return None
    for candidate in (text, text.splitlines()[-1]):
        try:
            data = json.loads(candidate)
            if isinstance(data, dict):
                return data
        except ValueError:
            continue
    return None


def _kill(proc) -> None:
    try:
        if proc and proc.returncode is None:
            proc.kill()
    except ProcessLookupError:
        pass
