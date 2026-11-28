import asyncio
import time

from app.config import Settings
from app.errorlog import ErrorLog
from app.jobs import ERROR_JOB_KEEP_SECONDS, JobManager


def make(tmp_path):
    s = Settings(data_dir=tmp_path / "data", work_root=tmp_path / "work", file_ttl_minutes=30)
    jm = JobManager(s, ErrorLog(tmp_path / "log.json"), updater=None, messages={})
    jm.files_dir.mkdir(parents=True)
    jm.work_dir.mkdir(parents=True)
    return jm


def test_expire_removes_file_and_row(tmp_path):
    async def run():
        jm = make(tmp_path)
        now = time.time()
        job = jm.submit("https://www.youtube.com/watch?v=x", "video", "video", "en")
        d = jm.files_dir / job.id
        d.mkdir()
        (d / "a.mp4").write_bytes(b"x")
        job.status, job.ready_at, job.expires_at, job.file_path = "ready", now, now + 1800, str(d / "a.mp4")
        assert [j.id for j in jm.recent()] == [job.id]
        assert jm.expire(now + 60) == 0 and d.exists()
        assert jm.expire(now + 1801) == 1
        assert not d.exists() and job.id not in jm.jobs and jm.recent() == []

        err = jm.submit("u", "video", "audio", "en")
        err.status, err.finished_at = "error", now
        jm.expire(now + ERROR_JOB_KEEP_SECONDS + 1)
        assert err.id not in jm.jobs

        (jm.files_dir / "orphan").mkdir()
        (jm.work_dir / "stale").mkdir()
        jm.expire(now)
        assert not (jm.files_dir / "orphan").exists() and not (jm.work_dir / "stale").exists()
    asyncio.run(run())
