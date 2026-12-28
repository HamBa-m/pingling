"""FastAPI REST API and static WhatsApp-style UI mount for Pingling v0.3.0."""
from __future__ import annotations

import base64
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from pingling import __version__
from pingling.engine import DEFAULT_DB_PATH, DEFAULT_PACK_DIR, PinglingEngine
from pingling.llm import LLMUnavailableError
from pingling.logging_utils import get_log_path, log_event, read_recent_events, summarize_logs
from pingling.models import (
    AvatarUploadRequest,
    LLMProbeRequest,
    ProfileUpdateRequest,
    SendMessageRequest,
    SettingsUpdateRequest,
    WordClickRequest,
)
from pingling.perf import collect_system_perf

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    pack_dir: Path = DEFAULT_PACK_DIR,
    engine: PinglingEngine | None = None,
) -> FastAPI:
    eng_instance = engine or PinglingEngine(db_path=db_path, pack_dir=pack_dir)
    stop_event = threading.Event()

    def _reply_worker() -> None:
        while not stop_event.is_set():
            try:
                eng_instance.process_due_reply_jobs()
            except Exception:
                pass
            stop_event.wait(1.5)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        t = threading.Thread(target=_reply_worker, name="pingling-reply-worker", daemon=True)
        t.start()
        try:
            yield
        finally:
            stop_event.set()
            t.join(timeout=2.0)

    app = FastAPI(title="Pingling", version=__version__, lifespan=lifespan)
    app.state.engine = eng_instance

    @app.middleware("http")
    async def no_cache_static(request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/logs")
    def logs_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "logs.html")

    @app.get("/stats")
    def stats_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "stats.html")

    @app.get("/api/stats")
    def learning_stats(days: int = Query(default=14, ge=7, le=90)) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return eng.db.get_learning_stats(user_id=eng.user_id, days=days)

    @app.get("/api/logs/summary")
    def logs_summary() -> dict[str, Any]:
        return summarize_logs()

    @app.get("/api/logs")
    def logs_recent(
        limit: int = Query(default=200, ge=1, le=1000),
        event: str | None = Query(default=None),
    ) -> dict[str, Any]:
        return {"events": read_recent_events(limit=limit, event_filter=event or None)}

    @app.get("/api/logs/download")
    def logs_download() -> FileResponse:
        path = get_log_path()
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        return FileResponse(
            path,
            media_type="application/x-ndjson",
            filename="pingling.jsonl",
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return {"status": "ok", "version": __version__, "llm": eng.test_llm().model_dump()}

    @app.get("/api/system/perf")
    def system_perf() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        probe = eng.test_llm()
        return collect_system_perf(ping_ms=probe.latency_ms, reachable=probe.reachable)

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return eng.get_app_state()

    @app.put("/api/profile")
    def update_profile(payload: ProfileUpdateRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        updates: dict[str, Any] = {}
        for k, v in payload.model_dump().items():
            if v is None:
                continue
            if k == "gender":
                g = str(v).strip().lower()
                if g not in ("male", "female"):
                    raise HTTPException(status_code=400, detail="Gender must be 'male' or 'female'.")
                updates[k] = g
            elif isinstance(v, str):
                updates[k] = v.strip()
            else:
                updates[k] = v
        bio = eng.db.update_user_profile(updates, user_id=eng.user_id)
        return {"user": bio, "state": eng.get_app_state()}

    @app.get("/api/profile/stats")
    def profile_stats() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return eng.db.get_profile_stats(user_id=eng.user_id)

    @app.post("/api/profile/avatar")
    def upload_avatar(payload: AvatarUploadRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        raw_url = payload.data_url.strip()
        if not raw_url.startswith("data:image/") or ";base64," not in raw_url:
            raise HTTPException(status_code=400, detail="Invalid image format. Use PNG, JPEG, or WebP.")
        header, b64_data = raw_url.split(";base64,", 1)
        mime = header.replace("data:", "", 1).lower()
        ext_map = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
        ext = ext_map.get(mime)
        if ext is None:
            raise HTTPException(status_code=400, detail="Unsupported image type. Use PNG, JPEG, or WebP.")
        try:
            img_bytes = base64.b64decode(b64_data, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Corrupt base64 image data.") from exc
        if len(img_bytes) > 5 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Image must be 5 MB or smaller.")

        avatars_dir = STATIC_DIR / "avatars"
        avatars_dir.mkdir(parents=True, exist_ok=True)
        target = avatars_dir / f"user{ext}"
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_bytes(img_bytes)
        tmp.replace(target)
        # Remove stale user.* files with other extensions so only one active file exists
        for other_ext in (".jpg", ".png", ".webp"):
            if other_ext != ext:
                stale = avatars_dir / f"user{other_ext}"
                if stale.exists():
                    stale.unlink()

        avatar_url = f"/static/avatars/user{ext}"
        bio = eng.db.update_user_profile({"avatar_url": avatar_url}, user_id=eng.user_id)
        return {"avatar_url": avatar_url, "user": bio, "state": eng.get_app_state()}

    @app.get("/api/chats/{persona_id}/messages")
    def get_messages(persona_id: str) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        try:
            return eng.get_chat_messages(persona_id)
        except AssertionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/chats/{persona_id}/messages")
    def post_message(persona_id: str, payload: SendMessageRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        try:
            return eng.enqueue_or_send_message(persona_id, payload.text)
        except AssertionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LLMUnavailableError as exc:
            log_event(
                "api_error",
                level="ERROR",
                path=f"/api/chats/{persona_id}/messages",
                method="POST",
                status_code=503,
                error=type(exc).__name__,
                detail=str(exc)[:240],
            )
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            log_event(
                "api_error",
                level="ERROR",
                path=f"/api/chats/{persona_id}/messages",
                method="POST",
                status_code=500,
                error=type(exc).__name__,
                detail=str(exc)[:240],
            )
            raise

    @app.delete("/api/chats/{persona_id}/messages")
    def clear_chat(persona_id: str) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        try:
            eng.clear_chat(persona_id)
            return {"ok": True, "state": eng.get_app_state()}
        except AssertionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/messages/{message_id}/click")
    def click_word(message_id: str, payload: WordClickRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        try:
            return eng.record_word_click(message_id, payload.item_id)
        except AssertionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/jobs/flush")
    def flush_jobs() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        processed = eng.process_due_reply_jobs()
        return {"processed": processed, "state": eng.get_app_state()}

    @app.post("/api/proactive/tick")
    def proactive_tick(force_persona_id: str | None = None) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        created = eng.check_proactive(force_persona_id=force_persona_id)
        return {"created": created, "state": eng.get_app_state()}

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return eng.get_settings().model_dump()

    @app.put("/api/settings")
    def put_settings(payload: SettingsUpdateRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        cur = eng.get_settings()
        updates = {k: v for k, v in payload.model_dump().items() if v is not None}
        return eng.update_settings(cur.model_copy(update=updates)).model_dump()

    @app.post("/api/settings/test-llm")
    def test_llm(payload: LLMProbeRequest) -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        return eng.test_llm(base_url=payload.llm_base_url, api_key=payload.llm_api_key).model_dump()

    @app.post("/api/reset")
    def reset_progress() -> dict[str, Any]:
        eng: PinglingEngine = app.state.engine
        eng.db.reset_progress(eng.user_id)
        return {"ok": True, "state": eng.get_app_state()}

    return app
