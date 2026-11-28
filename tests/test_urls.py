import pytest

from app.urls import InvalidURL, classify

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={VID}",
    f"http://youtube.com/watch?v={VID}&t=42s",
    f"https://m.youtube.com/watch?v={VID}",
    f"https://music.youtube.com/watch?v={VID}&feature=share",
    f"https://youtu.be/{VID}",
    f"https://youtu.be/{VID}?si=abc",
    f"https://www.youtube.com/shorts/{VID}",
    f"youtube.com/watch?v={VID}",
    f"  https://www.youtube.com/watch?v={VID}  ",
])
def test_single_video(url):
    t = classify(url)
    assert t.kind == "video"
    assert t.url == f"https://www.youtube.com/watch?v={VID}"


@pytest.mark.parametrize("url", [
    f"https://www.youtube.com/watch?v={VID}&list=RDdQw4w9WgXcQ&start_radio=1",
    f"https://youtu.be/{VID}?list=PL1234567890abcdef",
    f"https://music.youtube.com/watch?v={VID}&list=RDAMVM{VID}",
])
def test_watch_with_list_is_single_video(url):
    t = classify(url)
    assert t.kind == "video"
    assert "list=" not in t.url


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/playlist?list=PLx0sYbCqOb8TBPRdmBHs5Iftvv9TPboYG",
    "https://music.youtube.com/playlist?list=OLAK5uy_kXyz123",
    "https://m.youtube.com/playlist?list=PL123abc",
])
def test_playlist(url):
    t = classify(url)
    assert t.kind == "playlist"
    assert t.url.startswith("https://www.youtube.com/playlist?list=")


@pytest.mark.parametrize("url", [
    "", "   ", "hello",
    f"https://vimeo.com/{VID}",
    f"https://www.youtube.com.evil.example/watch?v={VID}",
    f"https://notyoutube.com/watch?v={VID}",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/@somechannel",
    "https://www.youtube.com/playlist",
    "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
    f"javascript:alert(1)//youtube.com/watch?v={VID}",
])
def test_rejected(url):
    with pytest.raises(InvalidURL):
        classify(url)
