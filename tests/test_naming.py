from app.naming import MAX_STEM, UniqueNamer, sanitize


def test_forbidden_chars_become_spaces():
    assert sanitize('AC/DC: "Back In Black" <Live> | 1980?*') == "AC DC Back In Black Live 1980"


def test_control_chars_and_collapse():
    assert sanitize("a\tb\n\x00c   d") == "a b c d"


def test_trailing_dots_and_spaces():
    assert sanitize("Wait for it... ") == "Wait for it"


def test_keeps_unicode():
    assert sanitize("Canción ñandú — 日本語") == "Canción ñandú — 日本語"


def test_reserved_names():
    assert sanitize("CON") == "CON_"
    assert sanitize("nul") == "nul_"
    assert sanitize("com1.final") == "com1.final_"
    assert sanitize("Console") == "Console"


def test_length_cap():
    s = sanitize("x" * 400)
    assert len(s) == MAX_STEM
    s2 = sanitize("a" * 149 + " ." + "b" * 10)
    assert len(s2) <= MAX_STEM and not s2.endswith((" ", "."))


def test_empty_fallback():
    assert sanitize("???") == "download"
    assert sanitize(None) == "download"


def test_dedupe():
    n = UniqueNamer()
    assert n.name("Song", "mp3") == "Song.mp3"
    assert n.name("Song", "mp3") == "Song (2).mp3"
    assert n.name("song", "mp3") == "song (3).mp3"
    assert n.name("Song", "mp4") == "Song.mp4"


def test_content_disposition_rfc5987():
    from app.naming import content_disposition
    h = content_disposition("Canción ñ (2).mp4")
    assert h.startswith("attachment; ")
    assert "filename*=UTF-8''Canci%C3%B3n%20%C3%B1%20%282%29.mp4" in h
    assert 'filename="Cancin (2).mp4"' in h
    assert 'filename="download.mp3"' in content_disposition("日本語.mp3")
