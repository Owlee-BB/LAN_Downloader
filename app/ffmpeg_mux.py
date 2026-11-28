"""Pure FFmpeg command builders for the final MP4 and MP3."""
from __future__ import annotations

from dataclasses import dataclass

FFMPEG = "ffmpeg"
BASE = [FFMPEG, "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]


@dataclass(frozen=True)
class AudioInput:
    path: str
    lang_tag: str
    title: str
    transcode: bool  # convert to AAC 192k


@dataclass(frozen=True)
class SubInput:
    path: str
    lang_tag: str
    title: str


def build_mp4_command(
    *,
    video: str,
    reencode: bool,
    audios: list[AudioInput],
    subs: list[SubInput],
    cover: str | None,
    title: str,
    output: str,
) -> list[str]:
    """Video, then every audio track (first = original/default), every subtitle, then cover."""
    cmd = list(BASE)
    inputs = [video] + [a.path for a in audios] + [s.path for s in subs]
    if cover:
        inputs.append(cover)
    for p in inputs:
        cmd += ["-i", p]

    idx = 0
    cmd += ["-map", f"{idx}:v:0"]
    for _ in audios:
        idx += 1
        cmd += ["-map", f"{idx}:a:0"]
    for _ in subs:
        idx += 1
        cmd += ["-map", f"{idx}:s:0"]
    if cover:
        idx += 1
        cmd += ["-map", f"{idx}:v:0"]

    cmd += ["-map_metadata", "-1", "-map_chapters", "-1"]

    # Main video
    if reencode:
        cmd += ["-c:v:0", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-c:v:0", "copy"]
    cmd += ["-disposition:v:0", "default"]

    # Audio
    for i, a in enumerate(audios):
        if a.transcode:
            cmd += [f"-c:a:{i}", "aac", f"-b:a:{i}", "192k"]
        else:
            cmd += [f"-c:a:{i}", "copy"]
        cmd += [
            f"-metadata:s:a:{i}", f"language={a.lang_tag}",
            f"-metadata:s:a:{i}", f"title={a.title}",
            f"-metadata:s:a:{i}", f"handler_name={a.title}",  # MP4 stores track names here
            f"-disposition:a:{i}", "default" if i == 0 else "0",
        ]

    # Subtitles: all off by default
    for i, s in enumerate(subs):
        cmd += [
            f"-c:s:{i}", "mov_text",
            f"-metadata:s:s:{i}", f"language={s.lang_tag}",
            f"-metadata:s:s:{i}", f"title={s.title}",
            f"-metadata:s:s:{i}", f"handler_name={s.title}",
            f"-disposition:s:{i}", "0",
        ]

    # Cover art
    if cover:
        cmd += ["-c:v:1", "copy", "-disposition:v:1", "attached_pic"]

    cmd += ["-metadata", f"title={title}", "-movflags", "+faststart", "-f", "mp4", output]
    return cmd


def build_mp3_command(*, audio: str, cover: str | None, title: str, output: str) -> list[str]:
    cmd = list(BASE) + ["-i", audio]
    if cover:
        cmd += ["-i", cover]
    cmd += ["-map", "0:a:0"]
    if cover:
        cmd += ["-map", "1:v:0"]
    cmd += ["-map_metadata", "-1", "-c:a", "libmp3lame", "-b:a", "320k"]
    if cover:
        cmd += [
            "-c:v", "copy", "-disposition:v:0", "attached_pic",
            "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)",
        ]
    cmd += ["-id3v2_version", "3", "-metadata", f"title={title}", "-f", "mp3", output]
    return cmd


def build_thumbnail_command(src: str, output: str) -> list[str]:
    """Convert any thumbnail (webp/png/jpg) to a baseline JPG."""
    return list(BASE) + ["-i", src, "-frames:v", "1", "-q:v", "2", "-f", "image2", output]
