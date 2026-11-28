"""yt-dlp update logic (stable / nightly). Callers serialize updates with jobs."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path

_VERSION_SNIPPET = "import yt_dlp.version as v; print(v.__version__); print(getattr(v, 'CHANNEL', 'stable'))"


def pip_command(channel: str) -> list[str]:
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", "-U"]
    if channel == "nightly":
        cmd.append("--pre")
    return cmd + ["yt-dlp[default]"]


async def _run(cmd: list[str], timeout: float) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return -1, f"timed out after {timeout:.0f}s"
    return proc.returncode, out.decode("utf-8", "replace")


class Updater:
    def __init__(self, channel: str, state_path: Path) -> None:
        self.channel = channel
        self.state_path = Path(state_path)
        self.version: str = "?"
        self.version_channel: str = "?"
        self.tools: dict[str, str] = {}
        try:
            self.state: dict = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.state = {}

    async def refresh_version(self) -> str:
        code, out = await _run([sys.executable, "-c", _VERSION_SNIPPET], 60)
        if code == 0:
            lines = out.strip().splitlines()
            self.version = lines[0].strip() if lines else "?"
            self.version_channel = lines[1].strip() if len(lines) > 1 else "?"
        else:
            self.version, self.version_channel = "not installed", "?"
        return self.version

    async def refresh_tools(self) -> dict[str, str]:
        for name, cmd in (("deno", ["deno", "--version"]), ("ffmpeg", ["ffmpeg", "-version"])):
            try:
                code, out = await _run(cmd, 30)
                self.tools[name] = out.strip().splitlines()[0] if code == 0 and out.strip() else "unavailable"
            except OSError:
                self.tools[name] = "not found"
        return self.tools

    async def run_update(self, reason: str) -> dict:
        """Run pip now. The caller must hold the job lock so no download is running."""
        old = await self.refresh_version()
        code, out = await _run(pip_command(self.channel), 600)
        new = await self.refresh_version()
        result = {
            "time": time.time(), "reason": reason, "channel": self.channel,
            "ok": code == 0, "old": old, "new": new, "changed": old != new,
            "output": out[-6000:],
        }
        self.state = {k: v for k, v in result.items() if k != "output"}
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.state, indent=1), encoding="utf-8")
            os.replace(tmp, self.state_path)
        except OSError:
            pass
        return result
