from app import selection as sel


def v(fid, h, vcodec, fps=30, w=None, protocol="https", tbr=1000, acodec="none"):
    return {"format_id": fid, "height": h, "width": w or h * 16 // 9, "vcodec": vcodec,
            "acodec": acodec, "fps": fps, "protocol": protocol, "tbr": tbr, "ext": "mp4"}


def a(fid, acodec, abr, lang=None, note="", pref=-1):
    return {"format_id": fid, "vcodec": "none", "acodec": acodec, "abr": abr,
            "language": lang, "format_note": note, "language_preference": pref,
            "protocol": "https", "ext": "m4a" if acodec.startswith("mp4a") else "webm"}


STORYBOARD = {"format_id": "sb0", "ext": "mhtml", "vcodec": "none", "acodec": "none",
              "height": 90, "width": 160}


def test_normal_1080p_h264_no_reencode():
    fmts = [STORYBOARD, v("136", 720, "avc1.4d401f"), v("137", 1080, "avc1.640028"),
            v("248", 1080, "vp9"), v("399", 1080, "av01.0.08M.08")]
    c = sel.select_video(fmts)
    assert c.format_id == "137" and not c.reencode and c.res == 1080


def test_1080p_prefers_highest_fps():
    fmts = [v("137", 1080, "avc1.640028", fps=30), v("299", 1080, "avc1.64002a", fps=60),
            v("303", 1080, "vp9", fps=60)]
    c = sel.select_video(fmts)
    assert c.format_id == "299" and c.fps == 60 and not c.reencode


def test_no_1080_h264_takes_1440_vp9_over_720_h264():
    fmts = [v("136", 720, "avc1.4d401f"), v("248", 1080, "vp9"), v("271", 1440, "vp9"),
            v("313", 2160, "vp9")]
    c = sel.select_video(fmts)
    assert c.format_id == "271" and c.res == 1440 and c.reencode


def test_max_720_h264_no_reencode():
    fmts = [v("160", 144, "avc1"), v("135", 480, "avc1"), v("136", 720, "avc1.4d401f"),
            v("247", 720, "vp9")]
    c = sel.select_video(fmts)
    assert c.format_id == "136" and c.res == 720 and not c.reencode


def test_max_720_vp9_only_reencodes():
    c = sel.select_video([v("244", 480, "vp9"), v("247", 720, "vp9")])
    assert c.format_id == "247" and c.reencode


def test_vertical_short_uses_short_side():
    fmts = [v("137", 1920, "avc1.640028", w=1080), v("136", 1280, "avc1", w=720)]
    c = sel.select_video(fmts)
    assert c.format_id == "137" and c.res == 1080 and not c.reencode


def test_https_preferred_over_hls_at_same_quality():
    fmts = [v("96", 1080, "avc1.640028", protocol="m3u8_native", acodec="mp4a.40.2"),
            v("137", 1080, "avc1.640028")]
    assert sel.select_video(fmts).format_id == "137"


def test_multi_language_original_first():
    fmts = [
        a("140-0", "mp4a.40.2", 129, "es", "Spanish"),
        a("251-0", "opus", 140, "es", "Spanish"),
        a("140-1", "mp4a.40.2", 129, "en", "English original (default)", 10),
        a("251-1", "opus", 150, "en", "English original (default)", 10),
        a("139-1", "mp4a.40.5", 48, "en", "English original (default)", 10),
        a("140-2", "mp4a.40.2", 129, "de", "German"),
    ]
    tracks = sel.select_audio_tracks(fmts)
    assert [t.language for t in tracks] == ["en", "de", "es"]
    assert tracks[0].original and tracks[0].format_id == "140-1"
    assert tracks[0].title == "English (original)" and tracks[0].lang_tag == "eng"
    assert tracks[2].title == "Español" and tracks[2].lang_tag == "spa"
    assert not any(t.transcode for t in tracks)
    assert not tracks[1].original


def test_original_via_language_preference_only():
    fmts = [a("140-0", "mp4a.40.2", 129, "fr"), a("140-1", "mp4a.40.2", 129, "ja", pref=10)]
    assert sel.select_audio_tracks(fmts)[0].language == "ja"


def test_original_falls_back_to_info_language():
    fmts = [a("140-0", "mp4a.40.2", 129, "fr"), a("140-1", "mp4a.40.2", 129, "pt-BR")]
    assert sel.select_audio_tracks(fmts, info_language="pt")[0].language == "pt-BR"


def test_opus_only_language_is_transcoded():
    fmts = [a("140-1", "mp4a.40.2", 129, "en", "original", 10),
            a("251-0", "opus", 140, "it", "Italian"), a("250-0", "opus", 70, "it", "Italian")]
    tracks = sel.select_audio_tracks(fmts)
    it = tracks[1]
    assert it.language == "it" and it.transcode and it.format_id == "251-0"
    assert not tracks[0].transcode


def test_descriptive_and_drc_skipped_when_normal_exists():
    fmts = [a("140-drc", "mp4a.40.2", 200, "en", "original, DRC", 10),
            a("140", "mp4a.40.2", 129, "en", "original (default)", 10),
            a("141", "mp4a.40.2", 256, "en", "English descriptive", -10)]
    tracks = sel.select_audio_tracks(fmts)
    assert len(tracks) == 1 and tracks[0].format_id == "140"


def test_single_untagged_audio():
    tracks = sel.select_audio_tracks([a("140", "mp4a.40.2", 129), a("251", "opus", 160)])
    assert len(tracks) == 1 and tracks[0].format_id == "140" and tracks[0].lang_tag == "und"
    assert tracks[0].title == "Audio"


def test_mp3_source_highest_bitrate_original():
    fmts = [a("140-1", "mp4a.40.2", 129, "en", "original", 10),
            a("251-1", "opus", 160, "en", "original", 10),
            a("251-0", "opus", 170, "es", "Spanish")]
    c = sel.select_mp3_source(fmts)
    assert c.format_id == "251-1" and c.language == "en"


def test_manual_subtitles_only():
    info = {
        "subtitles": {
            "en": [{"ext": "json3", "url": "u1"}, {"ext": "vtt", "url": "u2"}],
            "es-419": [{"ext": "srv3", "url": "u3"}, {"ext": "vtt", "url": "u4"}],
            "live_chat": [{"ext": "json", "url": "chat"}],
        },
        "automatic_captions": {"fr": [{"ext": "vtt", "url": "auto"}],
                               "de": [{"ext": "vtt", "url": "auto2"}]},
    }
    subs = sel.select_subtitles(info)
    assert [s.language for s in subs] == ["en", "es-419"]
    assert [s.url for s in subs] == ["u2", "u4"]
    assert subs[1].lang_tag == "spa" and subs[1].title == "Español (419)"


def test_no_subtitles_when_only_auto_captions():
    assert sel.select_subtitles({"automatic_captions": {"en": [{"ext": "vtt", "url": "x"}]}}) == []


def test_plan_video_combines():
    info = {"language": "en",
            "formats": [v("137", 1080, "avc1.640028"), a("140", "mp4a.40.2", 129, "en")],
            "subtitles": {"en": [{"ext": "vtt", "url": "s"}]}}
    plan = sel.plan_video(info)
    assert plan.video.format_id == "137" and len(plan.audio) == 1 and len(plan.subtitles) == 1
