"""Settings from environment variables, plus the persisted session secret."""
from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _int(env, name, default, minimum=0):
    try:
        return max(minimum, int(env.get(name, default)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    admin_user: str = "admin"
    admin_password: str = "admin"
    file_ttl_minutes: int = 30
    log_ttl_hours: int = 0
    ytdlp_channel: str = "stable"
    update_interval_hours: int = 24
    default_language: str = "en"
    data_dir: Path = Path("/data")
    work_root: Path = Path("/tmp/lan_downloader")
    auto_update: bool = True

    @property
    def cookies_path(self) -> Path:
        return self.data_dir / "cookies.txt"


def load(env=None) -> Settings:
    env = os.environ if env is None else env
    channel = (env.get("YTDLP_CHANNEL") or "stable").strip().lower()
    lang = (env.get("DEFAULT_LANGUAGE") or "en").strip().lower()
    return Settings(
        admin_user=env.get("ADMIN_USER") or "admin",
        admin_password=env.get("ADMIN_PASSWORD") or "admin",
        file_ttl_minutes=_int(env, "FILE_TTL_MINUTES", 30, 1),
        log_ttl_hours=_int(env, "LOG_TTL_HOURS", 0, 0),
        ytdlp_channel=channel if channel in ("stable", "nightly") else "stable",
        update_interval_hours=_int(env, "UPDATE_INTERVAL_HOURS", 24, 0),
        default_language=lang if lang in ("en", "es") else "en",
        data_dir=Path(env.get("DATA_DIR") or "/data"),
        work_root=Path(env.get("WORK_ROOT") or "/tmp/lan_downloader"),
        auto_update=(env.get("AUTO_UPDATE", "1") != "0"),  # tests only
    )


def session_secret(data_dir: Path) -> str:
    """Random signing secret, generated on first start and kept in /data/settings.json."""
    path = data_dir / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if not data.get("session_secret"):
        data["session_secret"] = secrets.token_hex(32)
        data_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return data["session_secret"]
