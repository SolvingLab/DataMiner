"""DataMiner — FastAPI backend entry point."""

from __future__ import annotations
import asyncio
import json
import logging
import re
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, UploadFile, File, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from typing import Any

from app.config import DATA_DIR, ALLOWED_ORIGINS, ALLOWED_EXTENSIONS, MAX_UPLOAD_SIZE_MB
from app.services.session_service import SessionService
from app.services.file_service import FileService
from app.services import auth_service
from app.logging_config import setup_logging, new_trace_id, trace_id_var, session_id_var

SAFE_FILENAME_RE = re.compile(r"^(?!\.\.?$)[\w\-. ]+$")
SAFE_SESSION_RE = re.compile(r"^[0-9a-f]{16}$")

logger = logging.getLogger("dataminer")


def _validate_session_id(session_id: str) -> None:
    if not SAFE_SESSION_RE.match(session_id):
        raise HTTPException(status_code=400, detail="Invalid session ID format")


_bearer = HTTPBearer()


async def get_current_user(cred: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    try:
        payload = auth_service.verify_token(cred.credentials)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    from app.db import get_pool
    pool = get_pool()
    row = await pool.fetchrow("SELECT status FROM users WHERE id = $1", payload["sub"])
    if not row or row["status"] == "disabled":
        raise HTTPException(status_code=403, detail="Account is disabled")
    return payload


async def get_admin_user(user: dict = Depends(get_current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def _verify_session_owner(session_id: str, user_id: str) -> dict:
    session = await SessionService.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if session.get("user_id") != user_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return session


def _get_session_dir(user_id: str, session_id: str) -> Path:
    return DATA_DIR / user_id / "sessions" / session_id


@asynccontextmanager
async def lifespan(app: FastAPI):
    import os
    setup_logging(level="DEBUG" if os.getenv("ENV") != "production" else "INFO")

    from app.db import init_pool, close_pool
    from app.config import EXECUTOR_MODE, SANDBOX_IDLE_TIMEOUT
    await init_pool()
    await SessionService.init_db()

    cleanup_task = None
    if EXECUTOR_MODE == "docker":
        async def _idle_cleanup_loop():
            while True:
                await asyncio.sleep(60)
                try:
                    from app.executor.docker_exec import cleanup_idle_containers
                    await cleanup_idle_containers(SANDBOX_IDLE_TIMEOUT)
                except Exception as e:
                    logger.warning("Container cleanup failed: %s", e)
        cleanup_task = asyncio.create_task(_idle_cleanup_loop())

    yield

    if cleanup_task:
        cleanup_task.cancel()
    await close_pool()


app = FastAPI(title="DataMiner", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic Models ──

class SessionCreate(BaseModel):
    title: str = "New Chat"


class QueryRequest(BaseModel):
    query: str

    @property
    def safe_query(self) -> str:
        return self.query[:10000]


# ── Auth Endpoints ──

import time
from collections import defaultdict

_auth_attempts: dict[str, list[float]] = defaultdict(list)
_AUTH_WINDOW = 60
_AUTH_MAX = 10


def _check_rate_limit(ip: str) -> None:
    now = time.time()
    attempts = _auth_attempts[ip]
    _auth_attempts[ip] = [t for t in attempts if now - t < _AUTH_WINDOW]
    if len(_auth_attempts[ip]) >= _AUTH_MAX:
        raise HTTPException(status_code=429, detail="Too many attempts, please try later")
    _auth_attempts[ip].append(now)


class AuthRequest(BaseModel):
    username: str
    password: str


@app.post("/api/auth/register")
async def auth_register(body: AuthRequest, request: Request):
    _check_rate_limit(request.client.host if request.client else "unknown")
    try:
        return await auth_service.register(body.username, body.password)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/api/auth/login")
async def auth_login(body: AuthRequest, request: Request):
    _check_rate_limit(request.client.host if request.client else "unknown")
    try:
        return await auth_service.login(body.username, body.password)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))


# ── Admin Endpoints ──

@app.get("/api/admin/users")
async def admin_list_users(admin: dict = Depends(get_admin_user)):
    return {"users": await SessionService.list_all_users()}


@app.delete("/api/admin/users/{user_id}")
async def admin_delete_user(user_id: str, admin: dict = Depends(get_admin_user)):
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    await SessionService.delete_user(user_id)
    await SessionService.add_audit_log(admin["sub"], "delete_user", "user", user_id)
    return {"status": "deleted"}


@app.get("/api/admin/sessions")
async def admin_list_sessions(admin: dict = Depends(get_admin_user)):
    return {"sessions": await SessionService.list_all_sessions()}


@app.delete("/api/admin/sessions/{session_id}")
async def admin_delete_session(session_id: str, admin: dict = Depends(get_admin_user)):
    _validate_session_id(session_id)
    session = await SessionService.get_session(session_id)
    await SessionService.delete_session(session_id)
    if session and session.get("user_id"):
        import shutil
        session_dir = _get_session_dir(session["user_id"], session_id)
        if session_dir.exists():
            await asyncio.to_thread(shutil.rmtree, session_dir)
    await SessionService.add_audit_log(admin["sub"], "delete_session", "session", session_id)
    return {"status": "deleted"}


class RoleUpdate(BaseModel):
    role: str


@app.put("/api/admin/users/{user_id}/role")
async def admin_update_role(user_id: str, body: RoleUpdate, admin: dict = Depends(get_admin_user)):
    if body.role not in ("admin", "user"):
        raise HTTPException(status_code=400, detail="Invalid role")
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="Cannot change your own role")
    await SessionService.update_user_role(user_id, body.role)
    await SessionService.add_audit_log(admin["sub"], "update_role", "user", user_id, f"role={body.role}")
    return {"status": "ok"}


class PasswordReset(BaseModel):
    password: str


@app.put("/api/admin/users/{user_id}/password")
async def admin_reset_password(user_id: str, body: PasswordReset, admin: dict = Depends(get_admin_user)):
    import bcrypt
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    hashed = (await asyncio.to_thread(bcrypt.hashpw, body.password.encode(), bcrypt.gensalt())).decode()
    await SessionService.reset_user_password(user_id, hashed)
    await SessionService.add_audit_log(admin["sub"], "reset_password", "user", user_id)
    return {"status": "ok"}


@app.get("/api/admin/stats")
async def admin_stats(admin: dict = Depends(get_admin_user)):
    return await SessionService.get_stats()


class StatusUpdate(BaseModel):
    status: str


@app.put("/api/admin/users/{user_id}/status")
async def admin_update_status(user_id: str, body: StatusUpdate, admin: dict = Depends(get_admin_user)):
    if body.status not in ("active", "disabled"):
        raise HTTPException(status_code=400, detail="Invalid status")
    if user_id == admin["sub"]:
        raise HTTPException(status_code=400, detail="Cannot change your own status")
    await SessionService.update_user_status(user_id, body.status)
    await SessionService.add_audit_log(admin["sub"], "update_status", "user", user_id, f"status={body.status}")
    return {"status": "ok"}


@app.get("/api/admin/logs")
async def admin_get_logs(limit: int = 100, offset: int = 0, admin: dict = Depends(get_admin_user)):
    limit = min(max(limit, 1), 1000)
    offset = max(offset, 0)
    logs = await SessionService.list_audit_logs(limit, offset)
    return {"logs": logs}


# ── Session Endpoints ──

@app.post("/api/sessions")
async def create_session(body: SessionCreate, user: dict = Depends(get_current_user)):
    if user.get("role") != "admin":
        from app.config import MAX_MONTHLY_SESSIONS
        from app.db import get_pool
        pool = get_pool()
        month_count = await pool.fetchval(
            "SELECT COUNT(*) FROM sessions WHERE user_id = $1 AND created_at >= date_trunc('month', CURRENT_DATE)::text",
            user["sub"],
        )
        if (month_count or 0) >= MAX_MONTHLY_SESSIONS:
            raise HTTPException(
                status_code=429,
                detail=f"Monthly session limit reached ({MAX_MONTHLY_SESSIONS}). Please reuse existing sessions or wait until next month.",
            )
    result = await SessionService.create_session(body.title, user_id=user["sub"])
    session_dir = _get_session_dir(user["sub"], result["id"])
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / "outputs").mkdir(exist_ok=True)
    (session_dir / "uploads").mkdir(exist_ok=True)

    asyncio.create_task(_cleanup_old_session_outputs(user["sub"], result["id"]))

    return result


@app.get("/api/sessions")
async def get_sessions(limit: int = 50, offset: int = 0, user: dict = Depends(get_current_user)):
    sessions = await SessionService.list_sessions(limit, offset, user_id=user["sub"])
    return {"sessions": sessions}


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, user: dict = Depends(get_current_user)):
    session = await _verify_session_owner(session_id, user["sub"])
    return session


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str, user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])
    await SessionService.delete_session(session_id)
    import shutil
    session_dir = _get_session_dir(user["sub"], session_id)
    if session_dir.exists():
        await asyncio.to_thread(shutil.rmtree, session_dir)
    return {"status": "deleted"}


@app.get("/api/sessions/{session_id}/messages")
async def get_messages(session_id: str, user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])
    messages = await SessionService.get_messages(session_id)
    return {"messages": messages}


# ── File Upload ──

@app.post("/api/sessions/{session_id}/upload")
async def upload_file(session_id: str, file: UploadFile = File(...), user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])

    filename = file.filename or "unknown"
    if not SAFE_FILENAME_RE.match(filename):
        filename = re.sub(r"[^\w\-. ]", "_", filename)

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    max_bytes = MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(status_code=413, detail=f"File too large. Max: {MAX_UPLOAD_SIZE_MB}MB")
        chunks.append(chunk)
    content = b"".join(chunks)

    session_dir = _get_session_dir(user["sub"], session_id)
    fs = FileService(session_dir)
    try:
        result = await fs.save_upload(filename, content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    from app.memory.shared_memory import SharedMemory
    shared = SharedMemory(session_dir)
    shared.load()
    preview = result.get("preview", {})
    shared.add_file(
        filename=result["filename"],
        path=result["path"],
        extension=result["extension"],
        columns=preview.get("columns", []),
        shape=tuple(preview.get("shape", [0, 0])),
    )
    shared.save()

    return result


# ── Output Files ──

@app.get("/api/sessions/{session_id}/files")
async def list_files(session_id: str, user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])
    session_dir = _get_session_dir(user["sub"], session_id)
    fs = FileService(session_dir)
    return {"files": fs.list_output_files()}


@app.get("/api/sessions/{session_id}/files/{filename}/preview")
async def preview_file(session_id: str, filename: str, user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])
    if not SAFE_FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    session_dir = _get_session_dir(user["sub"], session_id)
    fs = FileService(session_dir)
    preview = fs.get_output_preview(filename, max_rows=50)
    if "error" in preview:
        raise HTTPException(status_code=404, detail=preview["error"])
    return preview


@app.get("/api/sessions/{session_id}/files/{filename}/download")
async def download_file(session_id: str, filename: str, user: dict = Depends(get_current_user)):
    await _verify_session_owner(session_id, user["sub"])
    if not SAFE_FILENAME_RE.match(filename):
        raise HTTPException(status_code=400, detail="Invalid filename")
    session_dir = _get_session_dir(user["sub"], session_id)
    fs = FileService(session_dir)
    file_path = fs.get_output_path(filename)
    if not file_path:
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(str(file_path), filename=filename)


# ── Usage Stats ──

@app.get("/api/usage")
async def get_usage(user: dict = Depends(get_current_user)):
    from app.db import get_pool
    from app.config import MAX_DAILY_EXECUTIONS, MAX_MONTHLY_SESSIONS
    pool = get_pool()
    daily_used = await pool.fetchval(
        "SELECT count FROM usage_log WHERE user_id = $1 AND date = CURRENT_DATE",
        user["sub"],
    ) or 0
    monthly_sessions = await pool.fetchval(
        "SELECT COUNT(*) FROM sessions WHERE user_id = $1 AND created_at >= date_trunc('month', CURRENT_DATE)::text",
        user["sub"],
    ) or 0
    is_admin = user.get("role") == "admin"
    return {
        "used": daily_used,
        "limit": MAX_DAILY_EXECUTIONS,
        "remaining": max(0, MAX_DAILY_EXECUTIONS - daily_used) if not is_admin else MAX_DAILY_EXECUTIONS,
        "monthly_sessions": monthly_sessions,
        "monthly_session_limit": MAX_MONTHLY_SESSIONS,
    }


# ── SSE Streaming (AI) ──

@app.post("/api/sessions/{session_id}/query/stream")
async def query_stream(session_id: str, body: QueryRequest, user: dict = Depends(get_current_user)):
    session = await _verify_session_owner(session_id, user["sub"])

    from app.agent.miner_agent import MinerAgent

    await SessionService.add_message(session_id, "user", body.safe_query)
    agent = MinerAgent(session_id=session_id, user_id=user["sub"], role=user.get("role", "user"))

    async def event_generator():
        tid = new_trace_id()
        trace_id_var.set(tid)
        session_id_var.set(session_id)
        logger.info("Stream started | query=%s", body.safe_query[:200])

        full_response = ""
        metadata: dict[str, Any] = {"trace_id": tid}
        try:
            async for event in agent.run_stream(body.safe_query):
                data = json.dumps(event, ensure_ascii=False)
                yield f"data: {data}\n\n"
                if event.get("type") == "content_delta":
                    full_response += event.get("content", "")
                if event.get("type") == "file_ready":
                    metadata.setdefault("output_files", []).append(event.get("name"))
                if event.get("type") == "code_block":
                    metadata["last_code"] = event.get("code", "")[:500]
                    metadata["last_language"] = event.get("language", "python")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception("Stream error in session %s", session_id)
            error_event = json.dumps(
                {"type": "error", "message": "An internal error occurred. Please try again."},
                ensure_ascii=False,
            )
            yield f"data: {error_event}\n\n"
            full_response = "[Error] Internal error"
        finally:
            if full_response.strip():
                await SessionService.add_message(session_id, "assistant", full_response, metadata)
            asyncio.create_task(
                _maybe_generate_title_bg(session_id, body.safe_query, session.get("title", ""))
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


async def _maybe_generate_title_bg(session_id: str, query: str, current_title: str):
    if current_title != "New Chat":
        return
    try:
        from app.llm import simple_ask
        title = await simple_ask(
            f'Generate a very short title (under 6 words, in the user\'s language) for a chat starting with: "{query[:200]}"\nReturn ONLY the title.',
            system="You are a title generator. Return only the short title.",
        )
        title = title.strip().strip('"').strip("'")[:50]
        if title:
            await SessionService.update_session_title(session_id, title)
    except Exception as e:
        logger.debug("Title generation failed: %s", e)
        try:
            await SessionService.update_session_title(session_id, query[:40])
        except Exception:
            logger.debug("Fallback title also failed for session %s", session_id)


MAX_KEPT_SESSION_OUTPUTS = 3


async def _cleanup_old_session_outputs(user_id: str, current_session_id: str):
    """Keep only the most recent N sessions' outputs, delete the rest."""
    try:
        sessions = await SessionService.list_sessions(limit=100, offset=0, user_id=user_id)
        if len(sessions) <= MAX_KEPT_SESSION_OUTPUTS:
            return

        keep_ids = {s["id"] for s in sessions[:MAX_KEPT_SESSION_OUTPUTS]}
        keep_ids.add(current_session_id)

        for session in sessions:
            if session["id"] in keep_ids:
                continue
            outputs_dir = _get_session_dir(user_id, session["id"]) / "outputs"
            if outputs_dir.exists() and any(outputs_dir.iterdir()):
                import shutil
                await asyncio.to_thread(shutil.rmtree, outputs_dir)
                outputs_dir.mkdir(exist_ok=True)
                logger.info("Cleaned outputs for old session %s", session["id"])
    except Exception as e:
        logger.warning("Session output cleanup failed: %s", e)


# ══════════════════════════════════════════════════════════════════
#  v2 API — Dataset search, details, preview, stats
# ══════════════════════════════════════════════════════════════════

@app.get("/api/v2/datasets/search")
async def search_datasets_api(
    q: str = "",
    organism: str = None,
    disease: str = None,
    tissue: str = None,
    data_type: str = None,
    min_std: int = 0,
    has_survival: bool = None,
    has_expression: bool = None,
    limit: int = 20,
    offset: int = 0,
    user: dict = Depends(get_current_user),
):
    from app.services.dataset_index import DatasetIndexService
    from dataclasses import asdict
    page = (offset // limit) + 1 if limit else 1
    result = await DatasetIndexService.search(
        query=q, source=None, organism=organism,
        disease=disease, tissue=tissue, data_type=data_type,
        min_standardization=min_std, has_survival=has_survival,
        has_expression=has_expression, page=page, per_page=min(limit, 50),
    )
    return {
        "datasets": [asdict(d) for d in result.hits],
        "total_count": result.total,
        "query": q,
        "page": result.page,
        "per_page": result.per_page,
    }


@app.get("/api/v2/datasets/{dataset_id:path}")
async def get_dataset_detail(
    dataset_id: str,
    user: dict = Depends(get_current_user),
):
    from app.services.dataset_index import DatasetIndexService
    hit = await DatasetIndexService.get_by_id(dataset_id)
    if not hit:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return hit.to_dict()


@app.get("/api/v2/datasets/{dataset_id:path}/recommendations")
async def get_dataset_recommendations(
    dataset_id: str,
    limit: int = 5,
    user: dict = Depends(get_current_user),
):
    from app.services.dataset_index import DatasetIndexService
    recs = await DatasetIndexService.get_recommendations(dataset_id, limit=min(limit, 20))
    return {"recommendations": [r.to_dict() for r in recs]}


@app.get("/api/v2/stats")
async def get_index_stats(user: dict = Depends(get_current_user)):
    from app.services.dataset_index import DatasetIndexService
    return await DatasetIndexService.get_stats()


# ── Health Check ──

@app.get("/api/health")
async def health_check():
    checks: dict[str, Any] = {"status": "ok", "service": "DataMiner v2"}

    try:
        from app.services.session_service import SessionService
        await SessionService.list_sessions(1, 0)
        checks["database"] = True
    except Exception:
        checks["database"] = False
        checks["status"] = "degraded"

    return checks


# ── Serve Frontend ──

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="spa")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8893)
