"""Job subprocess: ``python -m app.worker '<job json>'``.

Runs in a fresh interpreter per job, so an updated yt-dlp applies to the next job
without restarting the web server. Reports progress as JSON lines on stdout:

  {"event": "step", "step": "info"|"downloading"|"packaging"}
  {"event": "progress", "percent": 42.0, "index": 3, "total": 12}
  {"event": "meta", "title": "..."}
  {"event": "log", "message": "..."}                       (format decisions, for stderr/debug)
  {"event": "item_error", "index": 3, "url": "...", "title": "...", "key": "...", "raw": "..."}
  {"event": "done", "file": "...", "name": "...", "title": "...", "thumb": "...", "ok": 1, "total": 1}
  {"event": "error", "key": "...", "retryable": true, "raw": "..."}
"""
from __future__ import annotations


import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import zipfile
from pathlib import Path

from . import errors, ffmpeg_mux, mp4fix, naming, selection

_OUT = None  # JSON-lines channel (the real stdout)


def emit(event: str, **data) -> None:
    _OUT.write(json.dumps({"event": event, **data}, ensure_ascii=False) + "\n")
    _OUT.flush()


class StderrLogger:
    def debug(self, msg):  # yt-dlp routes normal screen output here when quiet
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        print(f"WARNING: {msg}", file=sys.stderr)

    def error(self, msg):
        print(msg, file=sys.stderr)


class PackagingError(Exception):
    pass


class Progress:
    """Overall percentage across the streams of one item and the items of a playlist."""

    def __init__(self, index: int = 1, total: int = 1) -> None:
        self.index, self.total = index, total
        self.weights: list[float] = [1.0]
        self.stream = 0
        self._last_emit = 0.0
        self._last_pct = -1.0

    def set_streams(self, sizes: list[float | None]) -> None:
        known = [s for s in sizes if s]
        avg = (sum(known) / len(known)) if known else 1.0
        self.weights = [s or avg for s in sizes] or [1.0]
        self.stream = 0

    def next_stream(self) -> None:
        self.stream += 1

    def _item_fraction(self, frac: float) -> float:
        done = sum(self.weights[: self.stream])
        cur = self.weights[self.stream] if self.stream < len(self.weights) else 0
        return min(1.0, (done + cur * frac) / sum(self.weights))

    def report(self, frac: float, force: bool = False) -> None:
        pct = ((self.index - 1) + self._item_fraction(frac)) / self.total * 100
        now = time.monotonic()
        if force or (now - self._last_emit >= 0.5 and abs(pct - self._last_pct) >= 0.5):
            self._last_emit, self._last_pct = now, pct
            emit("progress", percent=round(pct, 1), index=self.index, total=self.total)

    def hook(self, d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                self.report(min(1.0, d.get("downloaded_bytes", 0) / total))
        elif d.get("status") == "finished":
            self.report(1.0)


def base_opts(cookies: str | None) -> dict:
    opts = {
        "quiet": True,
        "noprogress": True,
        "logger": StderrLogger(),
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 5,
        "fragment_retries": 5,
        "overwrites": True,
        "continuedl": False,
        "writesubtitles": False,
        "writethumbnail": False,
    }
    if cookies and os.path.isfile(cookies):
        opts["cookiefile"] = cookies
    return opts


def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise PackagingError(f"ffmpeg failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stderr[-4000:]}")


def _size(f: dict) -> float | None:
    return f.get("filesize") or f.get("filesize_approx")


def _fmt(info: dict, fid: str) -> dict:
    return next(f for f in info["formats"] if str(f.get("format_id")) == fid)


def download_stream(ydl, info: dict, fid: str, stem: Path, progress: Progress) -> str:
    """Download one format with the same YoutubeDL that extracted it (its session and
    cookies are what make the stream URLs valid), the way yt-dlp's own process_info does."""
    fmt = _fmt(info, fid)
    new_info = {k: v for k, v in info.items() if k not in ("requested_formats", "requested_downloads")}
    new_info.update(fmt)
    path = f"{stem}.{fmt.get('ext') or 'bin'}"
    ok, _ = ydl.dl(path, new_info)
    if not ok or not os.path.isfile(path):
        raise RuntimeError(f"download of format {fid} failed")
    progress.next_stream()
    return path


def fetch_thumbnail(ydl, info: dict, work: Path) -> str | None:
    url = info.get("thumbnail")
    if not url:
        return None
    try:
        raw = work / "thumb_src"
        raw.write_bytes(ydl.urlopen(url).read())
        jpg = work / "thumb.jpg"
        run(ffmpeg_mux.build_thumbnail_command(str(raw), str(jpg)))
        return str(jpg)
    except Exception as exc:  # cover art is nice-to-have
        print(f"WARNING: thumbnail failed: {exc}", file=sys.stderr)
        return None


def build_item(YoutubeDL, opts: dict, url: str, kind: str, work: Path, progress: Progress,
               out_path_for) -> tuple[str, str, str | None]:
    """Build one MP4/MP3. Returns (file path, title, thumbnail jpg)."""
    work.mkdir(parents=True, exist_ok=True)
    with YoutubeDL(dict(opts, progress_hooks=[progress.hook])) as ydl:
        info = ydl.extract_info(url, download=False)
        title = info.get("title") or info.get("id") or "download"
        emit("meta", title=title)
        formats = info.get("formats") or []

        if kind == "video":
            plan = selection.plan_video(info)
            emit("log", message=f"video {plan.video.format_id}: {plan.video.reason}")
            for a in plan.audio:
                emit("log", message=f"audio {a.format_id} {a.lang_tag} '{a.title}'"
                                    f"{' -> AAC' if a.transcode else ''}")
            ids = [plan.video.format_id] + [a.format_id for a in plan.audio]
        else:
            src = selection.select_mp3_source(formats, info.get("language"))
            emit("log", message=f"mp3 source {src.format_id} ({src.acodec}, {src.abr} kbps)")
            ids = [src.format_id]

        progress.set_streams([_size(_fmt(info, i)) for i in ids])
        emit("step", step="downloading")
        progress.report(0.0, force=True)
        paths = [download_stream(ydl, info, fid, work / f"s{n}", progress)
                 for n, fid in enumerate(ids)]

        thumb = fetch_thumbnail(ydl, info, work)
        subs: list[ffmpeg_mux.SubInput] = []
        if kind == "video":
            for n, s in enumerate(plan.subtitles):
                try:
                    p = work / f"sub{n}.{s.ext}"
                    p.write_bytes(ydl.urlopen(s.url).read())
                    subs.append(ffmpeg_mux.SubInput(str(p), s.lang_tag, s.title))
                except Exception as exc:
                    print(f"WARNING: subtitle {s.language} failed: {exc}", file=sys.stderr)

    emit("step", step="packaging")
    stem = naming.sanitize(title)
    if kind == "video":
        out = out_path_for(stem, "mp4")
        audios = [ffmpeg_mux.AudioInput(p, a.lang_tag, a.title, a.transcode)
                  for p, a in zip(paths[1:], plan.audio)]
        cmd = ffmpeg_mux.build_mp4_command(
            video=paths[0], reencode=plan.video.reencode, audios=audios, subs=subs,
            cover=thumb, title=title, output=out)
        try:
            run(cmd)
        except PackagingError:
            if not subs:
                raise
            # A malformed subtitle file must not cost the whole video.
            print("WARNING: mux with subtitles failed; retrying without", file=sys.stderr)
            run(ffmpeg_mux.build_mp4_command(
                video=paths[0], reencode=plan.video.reencode, audios=audios, subs=[],
                cover=thumb, title=title, output=out))
        mp4fix.disable_subtitle_tracks(out)  # all subtitles off by default
    else:
        out = out_path_for(stem, "mp3")
        run(ffmpeg_mux.build_mp3_command(audio=paths[0], cover=thumb, title=title, output=out))
    return out, title, thumb


def _raw(exc: BaseException) -> str:
    return f"{exc}\n\n{''.join(traceback.format_exception(exc))}"


def _fail(exc: BaseException, packaging: bool = False) -> tuple[str, bool]:
    if packaging:
        return errors.UNKNOWN, False
    return errors.classify(str(exc))


def run_single(YoutubeDL, opts, job, work: Path, out_dir: Path) -> None:
    progress = Progress()
    out, title, thumb = build_item(
        YoutubeDL, opts, job["url"], job["kind"], work / "item", progress,
        lambda stem, ext: str(out_dir / f"{stem}.{ext}"))
    thumb_out = _keep_thumb(thumb, out_dir)
    emit("done", file=out, name=os.path.basename(out), title=title, thumb=thumb_out, ok=1, total=1)


def _keep_thumb(thumb: str | None, out_dir: Path) -> str | None:
    if not thumb:
        return None
    dest = out_dir / "thumb.jpg"
    shutil.copyfile(thumb, dest)
    return str(dest)


def run_playlist(YoutubeDL, opts, job, work: Path, out_dir: Path) -> None:
    with YoutubeDL(dict(opts, extract_flat="in_playlist", noplaylist=False)) as ydl:
        pl = ydl.extract_info(job["url"], download=False)
    entries = [e for e in (pl.get("entries") or []) if e]
    total = len(entries)
    pl_title = pl.get("title") or "playlist"
    emit("meta", title=pl_title)
    if not total:
        emit("error", key=errors.PLAYLIST_EMPTY, retryable=False, raw="playlist has no entries")
        return

    items_dir = work / "items"
    items_dir.mkdir(parents=True, exist_ok=True)
    namer = naming.UniqueNamer()
    built: list[tuple[str, str]] = []  # (path, arcname)
    failures: list[tuple[str, bool]] = []
    first_thumb = None
    for i, e in enumerate(entries, start=1):
        url = e.get("url") or e.get("webpage_url") or f"https://www.youtube.com/watch?v={e.get('id')}"
        if not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={e.get('id') or url}"
        progress = Progress(i, total)
        progress.report(0.0, force=True)
        packaging = [False]

        def out_path_for(stem, ext):
            packaging[0] = True
            name = namer.name(stem, ext)
            return str(items_dir / name)

        try:
            path, _title, thumb = build_item(
                YoutubeDL, opts, url, job["kind"], work / f"w{i}", progress, out_path_for)
            built.append((path, os.path.basename(path)))
            if first_thumb is None and thumb:
                first_thumb = _keep_thumb(thumb, out_dir)
        except Exception as exc:
            key, retry = _fail(exc, packaging[0])
            failures.append((key, retry))
            emit("item_error", index=i, url=url, title=e.get("title") or "", key=key, raw=_raw(exc))
        finally:
            shutil.rmtree(work / f"w{i}", ignore_errors=True)

    if not built:
        retry = bool(failures) and all(r for _, r in failures)
        emit("error", key=errors.UNKNOWN if retry else errors.PLAYLIST_EMPTY, retryable=retry,
             raw=f"0 of {total} playlist entries could be downloaded")
        return

    emit("step", step="packaging")
    zip_path = out_dir / f"{naming.sanitize(pl_title, 'playlist')}.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for path, arc in built:
            zf.write(path, arcname=arc)
            os.remove(path)
    emit("done", file=str(zip_path), name=zip_path.name, title=pl_title, thumb=first_thumb,
         ok=len(built), total=total)


def main(argv: list[str]) -> int:
    global _OUT
    _OUT = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)  # anything else that prints to stdout goes to stderr
    sys.stdout = sys.stderr

    job = json.loads(argv[1])
    work, out_dir = Path(job["work_dir"]), Path(job["out_dir"])
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    emit("step", step="info")
    packaging = False
    try:
        from yt_dlp import YoutubeDL
        opts = base_opts(job.get("cookies"))
        if job["target"] == "playlist":
            run_playlist(YoutubeDL, opts, job, work, out_dir)
        else:
            try:
                run_single(YoutubeDL, opts, job, work, out_dir)
            except PackagingError:
                packaging = True
                raise
    except Exception as exc:
        key, retry = _fail(exc, packaging)
        emit("error", key=key, retryable=retry, raw=_raw(exc))
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
