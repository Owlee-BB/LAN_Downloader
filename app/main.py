"""FastAPI app: routes, SSE progress, admin, and background tasks."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import admin as admin_mod
from . import cleanup, config, errors, naming, urls
from .errorlog import ErrorLog
from .jobs import TERMINAL, JobManager
from .updater import Updater

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("lan_downloader")

STATIC = Path(__file__).resolve().parent.parent / "static"


def load_messages() -> dict[str, dict[str, str]]:
    return {lang: json.loads((STATIC / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
            for lang in ("en", "es")}


async def update_loop(jobs: JobManager, settings: config.Settings) -> None:
    """Update on start, then every UPDATE_INTERVAL_HOURS. Never blocks the web page."""
    reason = "startup"
    while True:
        try:
            res = await jobs.update_now(reason)
            log.info("yt-dlp update (%s): ok=%s %s -> %s", reason, res["ok"], res["old"], res["new"])
            if not res["ok"]:
                jobs.errorlog.add(kind="update", message=f"Automatic update ({reason}) failed",
                                  raw=res.get("output", ""))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("update failed")
        if settings.update_interval_hours <= 0:
            return
        await asyncio.sleep(settings.update_interval_hours * 3600)
        reason = "scheduled"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = config.load()
    cleanup.wipe_work_root(settings.work_root)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    errorlog = ErrorLog(settings.data_dir / "error_log.json")
    updater = Updater(settings.ytdlp_channel, settings.data_dir / "update_state.json")
    await updater.refresh_version()
    await updater.refresh_tools()
    jobs = JobManager(settings, errorlog, updater, load_messages())
    jobs.start()
    app.state.settings, app.state.errorlog, app.state.updater, app.state.jobs = (
        settings, errorlog, updater, jobs)
    app.state.auth = admin_mod.AdminAuth(
        settings.admin_user, settings.admin_password, config.session_secret(settings.data_dir))
    tasks = [asyncio.create_task(cleanup.cleanup_loop(jobs, errorlog, settings.log_ttl_hours))]
    if settings.auto_update:
        tasks.append(asyncio.create_task(update_loop(jobs, settings)))
    log.info("LAN_Downloader ready (yt-dlp %s, channel %s)", updater.version, settings.ytdlp_channel)
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        await jobs.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _jobs(request: Request) -> JobManager:
    return request.app.state.jobs


# ---------- pages ----------

@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/admin", include_in_schema=False)
async def admin_page():
    return FileResponse(STATIC / "admin.html", headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse(STATIC / "favicon.svg", media_type="image/svg+xml")


@app.get("/healthz")
async def healthz():
    return {"ok": True}


# ---------- public API ----------

@app.get("/api/config")
async def get_config(request: Request):
    s = request.app.state.settings
    return {"version": request.app.state.updater.version, "default_language": s.default_language,
            "file_ttl_minutes": s.file_ttl_minutes}


class JobRequest(BaseModel):
    url: str
    kind: Literal["video", "audio"]
    lang: Literal["en", "es"] = "en"


@app.post("/api/jobs")
async def create_job(body: JobRequest, request: Request):
    try:
        target = urls.classify(body.url)
    except urls.InvalidURL:
        return JSONResponse({"error_key": errors.INVALID_LINK}, status_code=400)
    job = _jobs(request).submit(target.url, target.kind, body.kind, body.lang)
    return job.public()


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str, request: Request):
    job = _jobs(request).jobs.get(job_id)
    if not job:
        raise HTTPException(404)
    return job.public()


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str, request: Request):
    job = _jobs(request).jobs.get(job_id)
    if not job:
        raise HTTPException(404)

    async def stream():
        last = -1
        while True:
            ev = job._event
            if job.version != last:
                last = job.version
                yield f"data: {json.dumps(job.public(), ensure_ascii=False)}\n\n"
                if job.status in TERMINAL:
                    return
            try:
                await asyncio.wait_for(ev.wait(), timeout=15)
            except asyncio.TimeoutError:
                if await request.is_disconnected():
                    return
                yield ": keepalive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/recent")
async def recent(request: Request):
    return {"now": time.time(), "items": [j.public() for j in _jobs(request).recent()]}


def _ready_job(request: Request, job_id: str):
    job = _jobs(request).jobs.get(job_id)
    if not job or job.status != "ready" or not job.file_path or (job.expires_at or 0) <= time.time():
        raise HTTPException(404, detail=errors.UNKNOWN)
    return job


@app.api_route("/api/files/{job_id}", methods=["GET", "HEAD"])
async def get_file(job_id: str, request: Request):
    job = _ready_job(request, job_id)
    path = Path(job.file_path)
    if not path.is_file():
        raise HTTPException(404)
    media = {"mp4": "video/mp4", "mp3": "audio/mpeg", "zip": "application/zip"}.get(
        path.suffix.lstrip(".").lower(), "application/octet-stream")
    return FileResponse(path, media_type=media,
                        headers={"Content-Disposition": naming.content_disposition(job.file_name)})


@app.get("/api/files/{job_id}/thumb")
async def get_thumb(job_id: str, request: Request):
    job = _ready_job(request, job_id)
    if not job.thumb_path or not Path(job.thumb_path).is_file():
        raise HTTPException(404)
    return FileResponse(job.thumb_path, media_type="image/jpeg")


# ---------- admin ----------

def _require_admin(request: Request) -> None:
    if not request.app.state.auth.valid(request.cookies.get(admin_mod.COOKIE)):
        raise HTTPException(401)


class LoginRequest(BaseModel):
    user: str
    password: str


@app.post("/api/admin/login")
async def admin_login(body: LoginRequest, request: Request):
    auth: admin_mod.AdminAuth = request.app.state.auth
    result = auth.login(body.user, body.password)
    if result == "locked":
        return JSONResponse({"error": "locked", "retry_after": auth.lock_remaining()}, status_code=429)
    if result != "ok":
        return JSONResponse({"error": "bad"}, status_code=401)
    resp = JSONResponse({"ok": True})
    resp.set_cookie(admin_mod.COOKIE, auth.make_token(), max_age=admin_mod.SESSION_SECONDS,
                    httponly=True, samesite="strict", path="/")
    return resp


@app.post("/api/admin/logout")
async def admin_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(admin_mod.COOKIE, path="/")
    return resp


@app.get("/api/admin/debug")
async def admin_debug(request: Request):
    _require_admin(request)
    st = request.app.state
    jobs = st.jobs
    return {
        "ytdlp_version": st.updater.version,
        "ytdlp_channel": st.updater.version_channel,
        "configured_channel": st.settings.ytdlp_channel,
        "deno_version": st.updater.tools.get("deno", "?"),
        "ffmpeg_version": st.updater.tools.get("ffmpeg", "?"),
        "last_update": st.updater.state or None,
        "cookies": st.settings.cookies_path.is_file(),
        "busy": jobs.busy(),
        "updating": jobs.updating,
        "jobs": [j.public() for j in jobs.active()],
        "errors": st.errorlog.entries(),
        "now": time.time(),
    }


@app.post("/api/admin/update")
async def admin_update(request: Request):
    _require_admin(request)
    st = request.app.state
    if st.jobs.busy():
        return JSONResponse({"error": "busy"}, status_code=409)
    res = await st.jobs.update_now("admin button")
    st.errorlog.record_update(res)
    return {k: v for k, v in res.items() if k != "output"}
