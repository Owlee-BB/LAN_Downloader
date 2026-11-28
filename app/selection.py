"""Pure format selection from a yt-dlp info dict (no network, no yt-dlp import).

Every decision is returned with a human-readable ``reason`` so the worker can log it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import languages

TARGET_RES = 1080


@dataclass(frozen=True)
class VideoChoice:
    format_id: str
    res: int  # short side in pixels (1080 for 1920x1080 and for 1080x1920 Shorts)
    fps: float
    vcodec: str
    reencode: bool
    reason: str


@dataclass(frozen=True)
class AudioChoice:
    format_id: str
    language: str | None
    lang_tag: str  # ISO 639-2
    title: str
    original: bool
    acodec: str
    transcode: bool  # True when not AAC (video) -> convert to AAC 192k
    abr: float


@dataclass(frozen=True)
class SubtitleChoice:
    language: str
    lang_tag: str
    title: str
    url: str
    ext: str


@dataclass
class VideoPlan:
    video: VideoChoice
    audio: list[AudioChoice]
    subtitles: list[SubtitleChoice] = field(default_factory=list)


class NoFormats(Exception):
    """The video has no usable streams."""


# ---------- helpers ----------

def _num(v, default=0.0) -> float:
    try:
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


def _has(codec) -> bool:
    return bool(codec) and codec != "none"


def _res(f: dict) -> int:
    w, h = f.get("width"), f.get("height")
    if w and h:
        return int(min(w, h))
    return int(h or 0)


def _is_h264(f: dict) -> bool:
    return (f.get("vcodec") or "").lower().startswith("avc1")


def _is_aac(f: dict) -> bool:
    return (f.get("acodec") or "").lower().startswith("mp4a")


def _usable(f: dict) -> bool:
    return not f.get("has_drm") and f.get("ext") != "mhtml" and bool(f.get("format_id"))


def video_formats(formats: list[dict]) -> list[dict]:
    return [f for f in formats if _usable(f) and _has(f.get("vcodec")) and _res(f) > 0]


def audio_only_formats(formats: list[dict]) -> list[dict]:
    return [
        f for f in formats
        if _usable(f) and _has(f.get("acodec")) and not _has(f.get("vcodec"))
    ]


def _video_rank(f: dict):
    # Higher is better: fps, H.264 (avoids re-encode), plain https over HLS, bitrate.
    return (
        _num(f.get("fps"), 30.0),
        _is_h264(f),
        f.get("protocol") in ("https", "http"),
        not _has(f.get("acodec")),  # prefer video-only streams
        _num(f.get("tbr")),
    )


# ---------- video ----------

def select_video(formats: list[dict]) -> VideoChoice:
    vids = video_formats(formats)
    if not vids:
        raise NoFormats("no video streams")

    exact = [f for f in vids if _is_h264(f) and _res(f) == TARGET_RES]
    if exact:
        f = max(exact, key=_video_rank)
        return _choice(f, False, f"H.264 at {TARGET_RES}p, highest fps; no re-encode")

    above = [f for f in vids if _res(f) > TARGET_RES]
    if above:
        lowest = min(_res(f) for f in above)
        f = max((f for f in above if _res(f) == lowest), key=_video_rank)
        enc = not _is_h264(f)
        return _choice(
            f, enc,
            f"no {TARGET_RES}p H.264; lowest above {TARGET_RES}p is {lowest}p"
            + ("; re-encode to H.264" if enc else "; already H.264"),
        )

    best = max(_res(f) for f in vids)
    f = max((f for f in vids if _res(f) == best), key=_video_rank)
    enc = not _is_h264(f)
    return _choice(
        f, enc,
        f"nothing at or above {TARGET_RES}p; highest is {best}p"
        + ("; re-encode to H.264" if enc else "; already H.264"),
    )


def _choice(f: dict, reencode: bool, reason: str) -> VideoChoice:
    return VideoChoice(
        format_id=str(f["format_id"]), res=_res(f), fps=_num(f.get("fps"), 0.0),
        vcodec=f.get("vcodec") or "", reencode=reencode, reason=reason,
    )


# ---------- audio ----------

def _is_original(f: dict) -> bool:
    note = (f.get("format_note") or "").lower()
    return "original" in note or _num(f.get("language_preference"), -1) >= 10


def _is_secondary(f: dict) -> bool:
    note = (f.get("format_note") or "").lower()
    fid = str(f.get("format_id") or "").lower()
    return "descriptive" in note or "drc" in note or fid.endswith("-drc")


def _group_by_language(auds: list[dict]) -> dict[str | None, list[dict]]:
    tagged = [f for f in auds if f.get("language")]
    pool = tagged if tagged else auds
    groups: dict[str | None, list[dict]] = {}
    for f in pool:
        groups.setdefault(f.get("language") if tagged else None, []).append(f)
    return groups


def _original_language(groups: dict, info_language: str | None):
    for lang, fs in groups.items():
        if any(_is_original(f) for f in fs):
            return lang
    if info_language:
        for lang in groups:
            if lang and languages.primary(lang) == languages.primary(info_language):
                return lang
    return next(iter(groups))


def _main_streams(fs: list[dict]) -> list[dict]:
    """Drop descriptive-audio / DRC variants when a normal stream exists."""
    normal = [f for f in fs if not _is_secondary(f)]
    return normal or fs


def _audio_choice(f: dict, lang, original: bool, transcode: bool) -> AudioChoice:
    name = languages.display_name(lang) if lang else "Audio"
    return AudioChoice(
        format_id=str(f["format_id"]), language=lang, lang_tag=languages.iso639_2(lang),
        title=f"{name} (original)" if original and lang else name, original=original,
        acodec=f.get("acodec") or "", transcode=transcode, abr=_num(f.get("abr") or f.get("tbr")),
    )


def _abr(f: dict) -> float:
    return _num(f.get("abr") or f.get("tbr"))


def select_audio_tracks(formats: list[dict], info_language: str | None = None) -> list[AudioChoice]:
    """One track per language: best AAC, else best other (to be converted). Original first."""
    auds = audio_only_formats(formats)
    if not auds:
        raise NoFormats("no audio streams")
    groups = _group_by_language(auds)
    orig = _original_language(groups, info_language)
    out: list[AudioChoice] = []
    for lang in [orig] + sorted((k for k in groups if k != orig), key=lambda k: k or ""):
        fs = _main_streams(groups[lang])
        aac = [f for f in fs if _is_aac(f)]
        if aac:
            f = max(aac, key=_abr)
            out.append(_audio_choice(f, lang, lang == orig, False))
        else:
            f = max(fs, key=_abr)
            out.append(_audio_choice(f, lang, lang == orig, True))
    return out


def select_mp3_source(formats: list[dict], info_language: str | None = None) -> AudioChoice:
    """Highest-bitrate audio-only stream (any codec) in the original language."""
    auds = audio_only_formats(formats)
    if not auds:
        raise NoFormats("no audio streams")
    groups = _group_by_language(auds)
    orig = _original_language(groups, info_language)
    f = max(_main_streams(groups[orig]), key=_abr)
    return _audio_choice(f, orig, True, True)


# ---------- subtitles ----------

_SUB_EXT_PREF = ("vtt", "srt")


def select_subtitles(info: dict) -> list[SubtitleChoice]:
    """Manually uploaded subtitles only (``subtitles``), never ``automatic_captions``."""
    out = []
    for lang, tracks in sorted((info.get("subtitles") or {}).items()):
        if lang == "live_chat" or not tracks:
            continue
        pick = None
        for ext in _SUB_EXT_PREF:
            pick = next((t for t in tracks if t.get("ext") == ext and t.get("url")), None)
            if pick:
                break
        if not pick:
            continue
        out.append(SubtitleChoice(
            language=lang, lang_tag=languages.iso639_2(lang),
            title=languages.display_name(lang), url=pick["url"], ext=pick["ext"],
        ))
    return out


def plan_video(info: dict) -> VideoPlan:
    formats = info.get("formats") or []
    return VideoPlan(
        video=select_video(formats),
        audio=select_audio_tracks(formats, info.get("language")),
        subtitles=select_subtitles(info),
    )
