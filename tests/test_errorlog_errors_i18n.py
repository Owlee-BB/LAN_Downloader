import json
from pathlib import Path

import pytest

from app import errors
from app.errorlog import ErrorLog

ROOT = Path(__file__).resolve().parent.parent


def test_cap_keeps_newest(tmp_path):
    log = ErrorLog(tmp_path / "log.json", cap=200)
    for i in range(205):
        log.add(url=f"u{i}", message="m", now=1000 + i)
    entries = log.entries()
    assert len(entries) == 200
    assert entries[0]["url"] == "u204" and entries[-1]["url"] == "u5"
    # survives reload
    assert len(ErrorLog(tmp_path / "log.json").entries()) == 200


def test_clear_on_update_writes_result_first(tmp_path):
    log = ErrorLog(tmp_path / "log.json")
    log.add(url="a", message="x")
    log.add(url="b", message="y")
    log.record_update({"ok": True, "old": "2026.10.01", "new": "2026.11.20", "output": "pip..."})
    e = log.entries()
    assert len(e) == 1 and e[0]["kind"] == "update"
    assert "2026.10.01 -> 2026.11.20" in e[0]["message"]


def test_ttl_zero_never_prunes(tmp_path):
    log = ErrorLog(tmp_path / "log.json")
    log.add(message="old", now=0)
    assert log.prune(0, now=10**9) == 0
    assert len(log.entries()) == 1


def test_ttl_prunes_old(tmp_path):
    log = ErrorLog(tmp_path / "log.json")
    now = 1_000_000
    log.add(message="old", now=now - 3 * 3600)
    log.add(message="new", now=now - 1 * 3600)
    assert log.prune(2, now=now) == 1
    assert [e["message"] for e in log.entries()] == ["new"]


def test_corrupt_file_starts_empty(tmp_path):
    p = tmp_path / "log.json"
    p.write_text("{not json")
    assert ErrorLog(p).entries() == []


@pytest.mark.parametrize("raw,key,retry", [
    ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", errors.PRIVATE, False),
    ("ERROR: [youtube] abc: Video unavailable. This video has been removed by the uploader", errors.UNAVAILABLE, False),
    ("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate", errors.AGE_RESTRICTED, False),
    ("ERROR: [youtube] abc: Sign in to confirm you're not a bot", errors.AGE_RESTRICTED, True),
    ("ERROR: [youtube:tab] PLx: The playlist does not exist.", errors.PLAYLIST_EMPTY, False),
    ("ERROR: Unable to download webpage: <urlopen error [Errno -3] Temporary failure in name resolution>", errors.NETWORK, False),
    ("ERROR: [youtube] abc: Unable to extract nsig function code", errors.UNKNOWN, True),
    ("ERROR: Requested format is not available", errors.UNKNOWN, True),
])
def test_error_mapping(raw, key, retry):
    assert errors.classify(raw) == (key, retry)


def test_i18n_files_have_identical_keys():
    en = json.loads((ROOT / "static/i18n/en.json").read_text(encoding="utf-8"))
    es = json.loads((ROOT / "static/i18n/es.json").read_text(encoding="utf-8"))
    assert set(en) == set(es)
    assert all(isinstance(v, str) and v for v in en.values())
    assert all(isinstance(v, str) and v for v in es.values())
    for key in errors.ALL_KEYS:
        assert key in en
