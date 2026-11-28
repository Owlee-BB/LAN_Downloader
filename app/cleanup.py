"""Every-minute expiry of finished files and old error-log entries; start-up wipe."""
from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

log = logging.getLogger("lan_downloader.cleanup")
INTERVAL_SECONDS = 60


def wipe_work_root(root: Path) -> None:
    """Remove leftover partial/temp/finished files from a previous run."""
    if root.exists():
        for child in root.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
    root.mkdir(parents=True, exist_ok=True)


def run_once(jobs, errorlog, log_ttl_hours: int) -> None:
    removed = jobs.expire()
    pruned = errorlog.prune(log_ttl_hours)
    if removed or pruned:
        log.info("cleanup: %d expired downloads, %d old log entries", removed, pruned)


async def cleanup_loop(jobs, errorlog, log_ttl_hours: int) -> None:
    while True:
        await asyncio.sleep(INTERVAL_SECONDS)
        try:
            run_once(jobs, errorlog, log_ttl_hours)
        except Exception:
            log.exception("cleanup failed")
