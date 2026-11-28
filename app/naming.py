"""Pure Windows-safe file naming."""
from __future__ import annotations

import re

MAX_STEM = 150
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_SPACES = re.compile(r"\s+")
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {
    f"LPT{i}" for i in range(1, 10)
}


def _tidy(stem: str) -> str:
    return _SPACES.sub(" ", stem).strip().rstrip(". ").strip()


def sanitize(title: str | None, fallback: str = "download") -> str:
    """Turn a YouTube title into a safe Windows file stem (no extension)."""
    stem = _tidy(_FORBIDDEN.sub(" ", title or ""))
    if len(stem) > MAX_STEM:
        stem = _tidy(stem[:MAX_STEM])
    if not stem:
        stem = fallback
    if stem.split(".")[0].strip().upper() in _RESERVED:
        stem = f"{stem}_"
    return stem


class UniqueNamer:
    """Hands out file names, adding ' (2)', ' (3)'... to duplicates (case-insensitive)."""

    def __init__(self) -> None:
        self._used: set[str] = set()

    def name(self, stem: str, ext: str) -> str:
        candidate = f"{stem}.{ext}"
        n = 2
        while candidate.lower() in self._used:
            candidate = f"{stem} ({n}).{ext}"
            n += 1
        self._used.add(candidate.lower())
        return candidate


def content_disposition(filename: str) -> str:
    """attachment header with an ASCII fallback and an RFC 5987 UTF-8 ``filename*``."""
    from urllib.parse import quote

    ascii_name = filename.encode("ascii", "ignore").decode().replace('"', "").replace("\\", "")
    ascii_name = _tidy(ascii_name)
    if not ascii_name or ascii_name.startswith("."):
        ascii_name = "download" + (("." + filename.rsplit(".", 1)[-1]) if "." in filename else "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename, safe='')}"
