from app.ffmpeg_mux import AudioInput, SubInput, build_mp3_command, build_mp4_command


def _pairs(cmd, flag):
    return [cmd[i + 1] for i, x in enumerate(cmd) if x == flag]


def _val(cmd, flag):
    return cmd[cmd.index(flag) + 1]


def mp4(reencode=False, cover="c.jpg"):
    return build_mp4_command(
        video="v.mp4", reencode=reencode,
        audios=[AudioInput("en.m4a", "eng", "English (original)", False),
                AudioInput("es.webm", "spa", "Español", True)],
        subs=[SubInput("en.vtt", "eng", "English"), SubInput("de.vtt", "deu", "Deutsch")],
        cover=cover, title="My Video", output="out.mp4",
    )


def test_inputs_and_map_order():
    cmd = mp4()
    assert _pairs(cmd, "-i") == ["v.mp4", "en.m4a", "es.webm", "en.vtt", "de.vtt", "c.jpg"]
    assert _pairs(cmd, "-map")[:6] == ["0:v:0", "1:a:0", "2:a:0", "3:s:0", "4:s:0", "5:v:0"]


def test_video_copy_vs_reencode():
    assert _val(mp4(), "-c:v:0") == "copy"
    cmd = mp4(reencode=True)
    assert _val(cmd, "-c:v:0") == "libx264"
    assert _val(cmd, "-preset") == "veryfast" and _val(cmd, "-crf") == "18"
    assert "-r" not in cmd  # keep source frame rate


def test_audio_dispositions_languages_and_codecs():
    cmd = mp4()
    assert _val(cmd, "-disposition:a:0") == "default"
    assert _val(cmd, "-disposition:a:1") == "0"
    assert _val(cmd, "-c:a:0") == "copy"
    assert _val(cmd, "-c:a:1") == "aac" and _val(cmd, "-b:a:1") == "192k"
    meta = _pairs(cmd, "-metadata:s:a:0") + _pairs(cmd, "-metadata:s:a:1")
    assert "language=eng" in meta and "language=spa" in meta
    assert "title=English (original)" in meta
    assert "handler_name=English (original)" in meta


def test_subtitles_mov_text_off_by_default():
    cmd = mp4()
    for i, lang in [(0, "eng"), (1, "deu")]:
        assert _val(cmd, f"-c:s:{i}") == "mov_text"
        assert _val(cmd, f"-disposition:s:{i}") == "0"
        assert f"language={lang}" in _pairs(cmd, f"-metadata:s:s:{i}")


def test_cover_and_faststart():
    cmd = mp4()
    assert _val(cmd, "-disposition:v:1") == "attached_pic"
    assert _val(cmd, "-movflags") == "+faststart"
    assert cmd[-1] == "out.mp4"
    no_cover = mp4(cover=None)
    assert "attached_pic" not in no_cover and "c.jpg" not in no_cover


def test_mp3_command():
    cmd = build_mp3_command(audio="a.webm", cover="c.jpg", title="Song", output="o.mp3")
    assert _val(cmd, "-c:a") == "libmp3lame" and _val(cmd, "-b:a") == "320k"
    assert _pairs(cmd, "-map") == ["0:a:0", "1:v:0"]
    assert "title=Song" in _pairs(cmd, "-metadata")
    assert not any(m.startswith(("artist=", "album_artist=")) for m in _pairs(cmd, "-metadata"))
    assert _val(cmd, "-map_metadata") == "-1"
    assert "attached_pic" in cmd and cmd[-1] == "o.mp3"
