"""Pure YouTube URL validation and classification (no network)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

VIDEO_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
SHORT_HOSTS = {"youtu.be", "www.youtu.be"}

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_LIST_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")


class InvalidURL(ValueError):
    """The link is not a supported YouTube video or playlist link."""


@dataclass(frozen=True)
class Target:
    kind: str  # "video" or "playlist"
    url: str  # normalized URL handed to yt-dlp
    id: str


def _video(video_id: str) -> Target:
    if not _VIDEO_ID.match(video_id):
        raise InvalidURL("bad video id")
    return Target("video", f"https://www.youtube.com/watch?v={video_id}", video_id)


def classify(raw: str) -> Target:
    """Classify a pasted link.

    A watch URL that also carries ``list=`` is treated as the single video only,
    so a song opened from a YouTube Mix never downloads the whole Mix.
    """
    text = (raw or "").strip()
    if not text:
        raise InvalidURL("empty")
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
    except ValueError as exc:
        raise InvalidURL("unparseable") from exc
    if parts.scheme not in ("http", "https"):
        raise InvalidURL("scheme")
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")
    query = parse_qs(parts.query)

    if host in SHORT_HOSTS:
        segs = [s for s in path.split("/") if s]
        if len(segs) != 1:
            raise InvalidURL("youtu.be shape")
        return _video(segs[0])

    if host not in VIDEO_HOSTS:
        raise InvalidURL("host")

    if path == "/watch":
        vid = (query.get("v") or [""])[0]
        return _video(vid)
    if path.startswith("/shorts/"):
        segs = [s for s in path.split("/") if s]
        if len(segs) != 2:
            raise InvalidURL("shorts shape")
        return _video(segs[1])
    if path == "/playlist":
        list_id = (query.get("list") or [""])[0]
        if not _LIST_ID.match(list_id):
            raise InvalidURL("bad list id")
        return Target("playlist", f"https://www.youtube.com/playlist?list={list_id}", list_id)
    raise InvalidURL("path")
