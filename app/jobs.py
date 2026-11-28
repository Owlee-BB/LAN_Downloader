"""In-memory job queue: one job at a time, each in a fresh worker subprocess."""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import errors
from .config import Settings
from .errorlog import ErrorLog
from .updater import Updater

log = logging.getLogger("lan_downloader.jobs")

TERMINAL = ("ready", "error")
ERROR_JOB_KEEP_SECONDS = 600
APP_DIR = Path(__file__).resolve().parent.parent


@dataclass
class Job:
    id: str
    url: str
    kind: str  # "video" | "audio"
    target: str  # "video" | "playlist"
    lang: str = "en"
    status: str = "queued"  # queued, info, downloading, packaging, ready, error
    progress: float = 0.0
    index: int = 0
    items: int = 0
    title: str = ""
    thumb_path: str | None = None
    file_path: str | None = None
    file_name: str | None = None
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    ready_at: float | None = None
    expires_at: float | None = None
    ok: int = 0
    total: int = 0
    error_key: str | None = None
    retried: bool = False
    version: int = 0
    _event: asyncio.Event = field(default_factory=asyncio.Event, repr=False)

    def public(self) -> dict:
        return {
            "id": self.id, "url": self.url, "kind": self.kind,
            "playlist": self.target == "playlist", "status": self.status,
            "progress": round(self.progress, 1), "index": self.index, "items": self.items,
            "title": self.title, "has_thumb": bool(self.thumb_path), "file_name": self.file_name,
            "ready_at": self.ready_at, "expires_at": self.expires_at,
            "ok": self.ok, "total": self.total, "error_key": self.error_key,
        }


@dataclass
class WorkerResult:
    done: dict | None = None
    error: dict | None = None
    item_errors: list[dict] = field(default_factory=list)
    stderr: str = ""


class JobManager:
    def __init__(self, settings: Settings, errorlog: ErrorLog, updater: Updater,
                 messages: dict[str, dict[str, str]]) -> None:
        self.settings = settings
        self.errorlog = errorlog
        self.updater = updater
        self.messages = messages
        self.jobs: dict[str, Job] = {}
        self.queue: asyncio.Queue[Job] = asyncio.Queue()
        self.lock = asyncio.Lock()  # serializes downloads and yt-dlp updates
        self.running: Job | None = None
        self.updating = False
        self._proc: asyncio.subprocess.Process | None = None
        self._runner: asyncio.Task | None = None
        self.work_dir = settings.work_root / "work"
        self.files_dir = settings.work_root / "files"

    # ---------- lifecycle ----------

    def start(self) -> None:
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self._runner = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.kill()
        if self._runner:
            self._runner.cancel()
            try:
                await self._runner
            except (asyncio.CancelledError, Exception):
                pass

    # ---------- state ----------

    def _touch(self, job: Job) -> None:
        job.version += 1
        ev, job._event = job._event, asyncio.Event()
        ev.set()

    def busy(self) -> bool:
        return self.running is not None or not self.queue.empty() or self.updating

    def submit(self, url: str, target: str, kind: str, lang: str) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], url=url, kind=kind, target=target, lang=lang)
        self.jobs[job.id] = job
        self.queue.put_nowait(job)
        return job

    def active(self) -> list[Job]:
        return [j for j in self.jobs.values() if j.status not in TERMINAL]

    def recent(self) -> list[Job]:
        now = time.time()
        ready = [j for j in self.jobs.values()
                 if j.status == "ready" and j.expires_at and j.expires_at > now]
        return sorted(ready, key=lambda j: j.ready_at or 0, reverse=True)

    def message(self, key: str, lang: str) -> str:
        return self.messages.get(lang, {}).get(key) or self.messages.get("en", {}).get(key, key)

    # ---------- updates ----------

    async def update_now(self, reason: str) -> dict:
        """Update yt-dlp, waiting until no download is running."""
        async with self.lock:
            self.updating = True
            try:
                return await self.updater.run_update(reason)
            finally:
                self.updating = False

    # ---------- runner ----------

    async def _run_loop(self) -> None:
        while True:
            job = await self.queue.get()
            async with self.lock:
                self.running = job
                try:
                    await self._execute(job)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # never let one job kill the runner
                    log.exception("job %s crashed", job.id)
                    self._fail(job, errors.UNKNOWN, f"internal error: {exc!r}")
                finally:
                    self.running = None
                    shutil.rmtree(self.work_dir / job.id, ignore_errors=True)

    def _log(self, job: Job, message: str, raw: str = "", kind: str | None = None) -> None:
        self.errorlog.add(url=job.url, kind=kind or job.kind, message=message, raw=raw)

    def _raw(self, res: WorkerResult) -> str:
        parts = []
        if res.error:
            parts.append(res.error.get("raw") or "")
        if res.stderr.strip():
            parts.append("--- worker stderr ---\n" + res.stderr.strip())
        return "\n\n".join(p for p in parts if p)

    async def _execute(self, job: Job) -> None:
        res = await self._run_worker(job)
        if res.error and res.error.get("retryable") and not job.retried:
            job.retried = True
            key = res.error.get("key") or errors.UNKNOWN
            self._log(job, f"{self.message(key, job.lang)} — updating yt-dlp and retrying once",
                      self._raw(res))
            self.updating = True
            try:
                upd = await self.updater.run_update("auto-retry")
            finally:
                self.updating = False
            self._log(job, f"Auto-update {'ok' if upd['ok'] else 'FAILED'}: "
                           f"{upd['old']} -> {upd['new']}", upd.get("output", ""), kind="update")
            job.status, job.progress, job.index, job.items = "info", 0.0, 0, 0
            self._touch(job)
            res = await self._run_worker(job)
            if res.done:
                self._log(job, "Retry after update succeeded")

        for item in res.item_errors:
            key = item.get("key") or errors.UNKNOWN
            self._log(job, f"Playlist item {item.get('index')} skipped "
                           f"({item.get('title') or item.get('url')}): {self.message(key, job.lang)}",
                      item.get("raw", ""))

        if res.done:
            now = time.time()
            job.file_path = res.done["file"]
            job.file_name = res.done["name"]
            job.title = res.done.get("title") or job.title
            job.thumb_path = res.done.get("thumb")
            job.ok, job.total = res.done.get("ok", 1), res.done.get("total", 1)
            job.status, job.progress = "ready", 100.0
            job.ready_at = job.finished_at = now
            job.expires_at = now + self.settings.file_ttl_minutes * 60
            self._touch(job)
        else:
            err = res.error or {"key": errors.UNKNOWN, "raw": "worker exited without a result"}
            key = err.get("key") or errors.UNKNOWN
            self._log(job, self.message(key, job.lang) + (" (after retry)" if job.retried else ""),
                      self._raw(res))
            self._fail(job, key)

    def _fail(self, job: Job, key: str, raw: str | None = None) -> None:
        if raw:
            self._log(job, self.message(key, job.lang), raw)
        job.status, job.error_key, job.finished_at = "error", key, time.time()
        shutil.rmtree(self.files_dir / job.id, ignore_errors=True)
        self._touch(job)

    async def _run_worker(self, job: Job) -> WorkerResult:
        out_dir = self.files_dir / job.id
        shutil.rmtree(out_dir, ignore_errors=True)
        payload = {
            "id": job.id, "url": job.url, "kind": job.kind, "target": job.target,
            "work_dir": str(self.work_dir / job.id), "out_dir": str(out_dir),
            "cookies": str(self.settings.cookies_path) if self.settings.cookies_path.is_file() else None,
        }
        job.status = "info"
        self._touch(job)
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "app.worker", json.dumps(payload),
            cwd=str(APP_DIR), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            limit=1 << 20)
        self._proc = proc
        res = WorkerResult()
        stderr_chunks: list[str] = []

        async def read_stderr():
            size = 0
            async for line in proc.stderr:
                text = line.decode("utf-8", "replace")
                stderr_chunks.append(text)
                size += len(text)
                while size > 20000 and len(stderr_chunks) > 1:
                    size -= len(stderr_chunks.pop(0))

        err_task = asyncio.create_task(read_stderr())
        async for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            self._apply(job, ev, res)
        await proc.wait()
        await err_task
        self._proc = None
        res.stderr = "".join(stderr_chunks)
        if not res.done and not res.error:
            res.error = {"key": errors.UNKNOWN, "retryable": True,
                         "raw": f"worker exited with code {proc.returncode}"}
        return res

    def _apply(self, job: Job, ev: dict, res: WorkerResult) -> None:
        kind = ev.get("event")
        if kind == "step":
            job.status = ev.get("step", job.status)
        elif kind == "progress":
            job.status = "downloading"
            job.progress = float(ev.get("percent") or 0)
            job.index, job.items = int(ev.get("index") or 0), int(ev.get("total") or 0)
        elif kind == "meta":
            if not job.title or job.target != "playlist":
                job.title = ev.get("title") or job.title
            return  # no UI change needed
        elif kind == "log":
            log.info("job %s: %s", job.id, ev.get("message"))
            return
        elif kind == "item_error":
            res.item_errors.append(ev)
            return
        elif kind == "done":
            res.done = ev
            return
        elif kind == "error":
            res.error = ev
            return
        self._touch(job)

    # ---------- expiry ----------

    def expire(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        removed = 0
        for job in list(self.jobs.values()):
            if job.status == "ready" and job.expires_at and job.expires_at <= now:
                shutil.rmtree(self.files_dir / job.id, ignore_errors=True)
                del self.jobs[job.id]
                removed += 1
            elif job.status == "error" and (job.finished_at or now) + ERROR_JOB_KEEP_SECONDS <= now:
                del self.jobs[job.id]
        # Orphans: files or work dirs that no live job owns.
        for root in (self.files_dir, self.work_dir):
            if root.is_dir():
                for d in root.iterdir():
                    owner = self.jobs.get(d.name)
                    if owner is None or (root == self.work_dir and owner is not self.running):
                        shutil.rmtree(d, ignore_errors=True)
        return removed
