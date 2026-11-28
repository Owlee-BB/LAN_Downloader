"""JSON error log in /data with a size cap, age-based pruning and clear."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

CAP = 200


class ErrorLog:
    def __init__(self, path: Path, cap: int = CAP) -> None:
        self.path = Path(path)
        self.cap = cap
        self._lock = threading.Lock()
        self._entries: list[dict] = self._load()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [e for e in data if isinstance(e, dict)][-self.cap:]
        except (OSError, ValueError):
            return []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._entries, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def add(self, *, url: str = "", kind: str = "", message: str = "", raw: str = "",
            now: float | None = None) -> dict:
        entry = {
            "time": time.time() if now is None else now,
            "url": url, "kind": kind, "message": message, "raw": raw,
        }
        with self._lock:
            self._entries.append(entry)
            del self._entries[:-self.cap]
            self._save()
        return entry

    def entries(self) -> list[dict]:
        """Newest first."""
        with self._lock:
            return list(reversed(self._entries))

    def clear(self) -> None:
        with self._lock:
            self._entries = []
            self._save()

    def record_update(self, result: dict, now: float | None = None) -> dict:
        """Used by "Update program": clear the log, then write the update result first."""
        ok = result.get("ok")
        msg = (f"Update {'succeeded' if ok else 'failed'}: "
               f"{result.get('old') or '?'} -> {result.get('new') or '?'}")
        with self._lock:
            self._entries = []
        return self.add(kind="update", message=msg, raw=result.get("output", ""), now=now)

    def prune(self, ttl_hours: float, now: float | None = None) -> int:
        """Drop entries older than ttl_hours. ttl_hours <= 0 means never expire."""
        if ttl_hours <= 0:
            return 0
        cutoff = (time.time() if now is None else now) - ttl_hours * 3600
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.get("time", 0) >= cutoff]
            removed = before - len(self._entries)
            if removed:
                self._save()
        return removed
