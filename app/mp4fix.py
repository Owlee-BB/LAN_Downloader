"""Clear the 'track enabled' flag on MP4 subtitle tracks, in place.

FFmpeg's MP4 muxer force-enables the first track of each type when none is marked
default, so ``-disposition:s 0`` alone still leaves one subtitle track switched on.
The flag lives in the 24-bit ``flags`` field of each track's ``tkhd`` box (bit 0x1).
"""
from __future__ import annotations

import struct

_CONTAINERS = {b"moov", b"trak", b"mdia"}
_SUBTITLE_HANDLERS = {b"sbtl", b"text", b"subt"}


def _boxes(f, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        size, kind = struct.unpack(">I4s", f.read(8))
        header = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header:
            return
        yield kind, pos, pos + header, pos + size
        pos += size


def _find(f, start, end, kind):
    return next(((s, b, e) for k, s, b, e in _boxes(f, start, end) if k == kind), None)


def disable_subtitle_tracks(path: str) -> int:
    """Return the number of subtitle tracks whose enabled flag was cleared."""
    changed = 0
    with open(path, "r+b") as f:
        f.seek(0, 2)
        file_end = f.tell()
        moov = _find(f, 0, file_end, b"moov")
        if not moov:
            return 0
        for kind, _s, body, end in _boxes(f, moov[1], moov[2]):
            if kind != b"trak":
                continue
            tkhd = _find(f, body, end, b"tkhd")
            mdia = _find(f, body, end, b"mdia")
            if not tkhd or not mdia:
                continue
            hdlr = _find(f, mdia[1], mdia[2], b"hdlr")
            if not hdlr:
                continue
            f.seek(hdlr[1] + 8)  # version/flags (4) + pre_defined (4)
            if f.read(4) not in _SUBTITLE_HANDLERS:
                continue
            f.seek(tkhd[1])
            vf = struct.unpack(">I", f.read(4))[0]
            if vf & 0x1:
                f.seek(tkhd[1])
                f.write(struct.pack(">I", vf & ~0x1))
                changed += 1
    return changed
