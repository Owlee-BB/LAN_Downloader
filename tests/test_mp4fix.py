import json
import shutil
import subprocess

import pytest

from app.ffmpeg_mux import SubInput, AudioInput, build_mp4_command
from app.mp4fix import disable_subtitle_tracks

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")

VTT = "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHola\n"


def test_subtitles_end_up_disabled(tmp_path):
    v, a = tmp_path / "v.mp4", tmp_path / "a.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(v)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine", "-t", "1",
                    "-c:a", "aac", str(a)], check=True)
    subs = []
    for lang in ("es", "en"):
        p = tmp_path / f"{lang}.vtt"
        p.write_text(VTT)
        subs.append(SubInput(str(p), {"es": "spa", "en": "eng"}[lang], lang))
    out = tmp_path / "out.mp4"
    subprocess.run(build_mp4_command(video=str(v), reencode=False,
                                     audios=[AudioInput(str(a), "eng", "English", False)],
                                     subs=subs, cover=None, title="t", output=str(out)), check=True)
    assert disable_subtitle_tracks(str(out)) == 1  # ffmpeg had force-enabled the first one
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type:stream_disposition=default",
         "-of", "json", str(out)], capture_output=True, text=True, check=True).stdout)
    defaults = {(s["codec_type"], i): s["disposition"]["default"] for i, s in enumerate(probe["streams"])}
    assert defaults[("video", 0)] == 1 and defaults[("audio", 1)] == 1
    assert defaults[("subtitle", 2)] == 0 and defaults[("subtitle", 3)] == 0
    assert disable_subtitle_tracks(str(out)) == 0  # idempotent
