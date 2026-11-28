"""Map raw yt-dlp / worker failures to a small set of i18n keys."""
from __future__ import annotations

import re

INVALID_LINK = "err_invalid_link"
PRIVATE = "err_private"
UNAVAILABLE = "err_unavailable"
AGE_RESTRICTED = "err_age_restricted"
PLAYLIST_EMPTY = "err_playlist_empty"
NETWORK = "err_network"
UNKNOWN = "err_unknown"

ALL_KEYS = [INVALID_LINK, PRIVATE, UNAVAILABLE, AGE_RESTRICTED, PLAYLIST_EMPTY, NETWORK, UNKNOWN]

# (pattern, key, retryable-after-update). First match wins; order matters.
_RULES: list[tuple[re.Pattern, str, bool]] = [
    (re.compile(r"unsupported url|is not a valid url", re.I), INVALID_LINK, False),
    (re.compile(r"playlist does not exist|playlist.*(empty|unavailable|private)|"
                r"this playlist type is unviewable", re.I), PLAYLIST_EMPTY, False),
    (re.compile(r"private video|video is private|members[- ]only|join this channel", re.I),
     PRIVATE, False),
    (re.compile(r"confirm your age|age[- ]restricted|inappropriate for some users", re.I),
     AGE_RESTRICTED, False),
    # Bot check: a yt-dlp update often helps, so it's retryable.
    (re.compile(r"sign in to confirm you.?re not a bot|sign in to confirm", re.I),
     AGE_RESTRICTED, True),
    (re.compile(r"video unavailable|has been removed|no longer available|video is not available|"
                r"account .*terminated|does not exist|copyright|blocked it in your country|"
                r"not made this video available|live event will begin|premieres in|"
                r"this live event has ended", re.I), UNAVAILABLE, False),
    (re.compile(r"unable to download webpage|timed out|timeout|connection (reset|refused|aborted)|"
                r"temporary failure in name resolution|name or service not known|"
                r"network is unreachable|getaddrinfo|no route to host|"
                r"remote end closed connection", re.I), NETWORK, False),
]


def classify(raw: str | None) -> tuple[str, bool]:
    """Return (i18n key, retryable). Anything unrecognised is treated as an
    extraction-type failure, which an update of yt-dlp may fix."""
    text = raw or ""
    for pattern, key, retry in _RULES:
        if pattern.search(text):
            return key, retry
    return UNKNOWN, True
