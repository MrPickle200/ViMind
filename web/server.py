"""FastAPI gateway serving the ViMind Web Chat UI and unified llama.cpp backend."""

from __future__ import annotations

import asyncio
import hmac
import json
import os
import sys
import unicodedata
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

import httpx
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import BadRequestError
from pydantic import BaseModel, BeforeValidator, Field, HttpUrl, field_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from web.llama_client import (
    DEFAULT_INFERENCE_CONFIG,
    MAX_MESSAGE_CHARS,
    MAX_MESSAGES,
    ContextOverflowError,
    InferenceConfig,
    probe_llama_server,
    stream_llama_completion,
    stream_mock_completion,
    trim_messages_for_context,
    validate_inference_url,
)
from web.store import (
    BackendKind,
    ChatTurnRecord,
    FeedbackNotFoundError,
    FeedbackRating,
    FeedbackReason,
    MessageFeedbackRecord,
    create_chat_store,
)
from web.traffic import fetch_cloudflare_traffic

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"
ASSETS_DIR = WEB_DIR / "assets"
CONFIG_LOG_PATH = WEB_DIR / "inference-config.log"


def _load_dotenv(env_path: Path) -> None:
    """Load simple KEY=VALUE lines from .env without overriding existing process env."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _mask_secret(secret: str) -> str:
    if not secret:
        return "EMPTY"
    if len(secret) <= 6:
        return "****"
    return f"****{secret[-4:]}"


def _append_config_log(source: str, url: str, api_key: str) -> None:
    ts = datetime.now(timezone.utc).isoformat()
    entry = f"{ts} | source={source} | url={url} | api_key={_mask_secret(api_key)}\n"
    with CONFIG_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(entry)


_load_dotenv(PROJECT_ROOT / ".env")


def _allow_private_urls() -> bool:
    return os.getenv("VIMIND_ALLOW_PRIVATE_INFERENCE_URL", "0") == "1"


def _load_initial_config() -> InferenceConfig:
    env_mode = os.getenv("VIMIND_BACKEND", "mock")
    mode: Literal["mock", "llama"] = "llama" if env_mode == "llama" else "mock"
    api_type_raw = os.getenv("VIMIND_INFERENCE_API_TYPE", "chat")
    api_type: Literal["chat", "completions"] = "completions" if api_type_raw == "completions" else "chat"
    return InferenceConfig(
        mode=mode,
        base_url=os.getenv("VIMIND_INFERENCE_URL", DEFAULT_INFERENCE_CONFIG.base_url),
        api_key=os.getenv("VIMIND_INFERENCE_API_KEY", ""),
        model=os.getenv("VIMIND_INFERENCE_MODEL", DEFAULT_INFERENCE_CONFIG.model),
        api_type=api_type,
        temperature=DEFAULT_INFERENCE_CONFIG.temperature,
        top_p=DEFAULT_INFERENCE_CONFIG.top_p,
        top_k=DEFAULT_INFERENCE_CONFIG.top_k,
        repetition_penalty=DEFAULT_INFERENCE_CONFIG.repetition_penalty,
        max_tokens=DEFAULT_INFERENCE_CONFIG.max_tokens,
    )


ACTIVE_CONFIG = _load_initial_config()
CHAT_STORE = create_chat_store()

app = FastAPI(title="ViMind Web Chat", version="1.0.0")

_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "VIMIND_CORS_ORIGINS",
        "https://vimind.tech,https://www.vimind.tech,http://127.0.0.1:8080,http://localhost:8080",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(..., min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content cannot be blank.")
        return value


class ChatCompletionRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=MAX_MESSAGES)
    model: str = DEFAULT_INFERENCE_CONFIG.model
    session_id: str = Field(default="", max_length=128)
    temperature: float = Field(default=DEFAULT_INFERENCE_CONFIG.temperature, ge=0.0, le=2.0)
    top_p: float = Field(default=DEFAULT_INFERENCE_CONFIG.top_p, ge=0.05, le=1.0)
    top_k: int = Field(default=DEFAULT_INFERENCE_CONFIG.top_k, ge=1, le=200)
    repetition_penalty: float = Field(default=DEFAULT_INFERENCE_CONFIG.repetition_penalty, ge=0.8, le=2.0)
    max_tokens: int = Field(default=DEFAULT_INFERENCE_CONFIG.max_tokens, ge=16, le=2048)

    @field_validator("messages")
    @classmethod
    def must_include_user_message(cls, value: list[ChatMessage]) -> list[ChatMessage]:
        if not any(msg.role == "user" for msg in value):
            raise ValueError("At least one user message is required.")
        return value


class AdminInferenceUpdate(BaseModel):
    mode: Literal["mock", "llama"] = "mock"
    base_url: str = ""
    api_key: str | None = None
    model: str = DEFAULT_INFERENCE_CONFIG.model
    api_type: Literal["chat", "completions"] = "chat"


class AdminInferenceProbe(BaseModel):
    base_url: str = ""
    api_key: str | None = None


class FeedbackRequest(BaseModel):
    message_id: str = Field(..., min_length=1, max_length=128)
    session_id: str = Field(..., min_length=1, max_length=128)
    rating: FeedbackRating
    reason: FeedbackReason | None = None
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("message_id", "session_id")
    @classmethod
    def id_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Identifier cannot be blank.")
        return stripped

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


def _parse_rating_filter(value: Literal["all", "positive", "negative"]) -> int | None:
    if value == "positive":
        return 1
    if value == "negative":
        return -1
    return None


def _require_admin(authorization: str | None) -> None:
    expected = os.getenv("VIMIND_ADMIN_TOKEN", "")
    if not expected:
        if os.getenv("VIMIND_ALLOW_LOCAL_ADMIN", "0") == "1":
            return
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình VIMIND_ADMIN_TOKEN trên server.",
        )
    prefix = "Bearer "
    if not authorization or not authorization.startswith(prefix):
        raise HTTPException(status_code=401, detail="Thiếu admin Bearer token.")
    provided = authorization[len(prefix) :].strip()
    if not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=403, detail="Admin token không hợp lệ.")


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
async def admin_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "admin.html")


@app.get("/about", include_in_schema=False)
async def author_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "author.html")


def _normalize_text(value):
    return unicodedata.normalize("NFC", value.strip()) if isinstance(value, str) else value


AuthorText = Annotated[str, BeforeValidator(_normalize_text), Field(min_length=1, max_length=200)]
AUTHOR_PATH = Path(os.getenv("VIMIND_AUTHOR_PATH", WEB_DIR / "data" / "author.json"))


class Project(BaseModel):
    title: AuthorText
    url: HttpUrl


class Achievement(BaseModel):
    title: AuthorText
    description: Annotated[str, BeforeValidator(_normalize_text), Field(min_length=1, max_length=4000)]


class AuthorProfile(BaseModel):
    title: AuthorText
    name: AuthorText
    location: AuthorText
    bio: Annotated[str, BeforeValidator(_normalize_text), Field(min_length=1, max_length=8000)]
    github: HttpUrl
    cv: HttpUrl | Literal[""] = ""
    projects: list[Project] = Field(max_length=100)
    achievements: list[Achievement] = Field(max_length=100)


@app.get("/api/author")
def read_author() -> AuthorProfile:
    path = AUTHOR_PATH if AUTHOR_PATH.exists() else STATIC_DIR / "author.json"
    return AuthorProfile.model_validate_json(path.read_bytes())


@app.put("/api/admin/author")
def save_author(profile: AuthorProfile, authorization: str | None = Header(default=None)) -> AuthorProfile:
    _require_admin(authorization)
    AUTHOR_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = AUTHOR_PATH.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text(profile.model_dump_json(indent=2), encoding="utf-8")
        temp.replace(AUTHOR_PATH)
    finally:
        temp.unlink(missing_ok=True)
    return profile


@app.get("/api/health")
async def health() -> JSONResponse:
    online = False
    if ACTIVE_CONFIG.mode == "llama" and ACTIVE_CONFIG.base_url:
        probe = probe_llama_server(ACTIVE_CONFIG.base_url, api_key=ACTIVE_CONFIG.api_key, timeout=2.5)
        online = probe["reachable"]
    return JSONResponse(
        {
            "ok": True,
            "app": "ViMind",
            "version": "v1.0",
            "mode": ACTIVE_CONFIG.mode,
            "inference_online": online,
            "model": ACTIVE_CONFIG.model,
        }
    )


@app.get("/api/models")
async def list_models() -> JSONResponse:
    return JSONResponse(
        {
            "models": [
                {
                    "id": "vimind-176m",
                    "name": "ViMind-176M",
                    "tag": "Continual",
                    "description": "176M parameter model (Math + Python + Replay)",
                },
                {
                    "id": "vimind-176m-pretrain",
                    "name": "ViMind-176M Base",
                    "tag": "Pretrain",
                    "description": "176M pretrained checkpoint (smollm-corpus)",
                },
            ]
        }
    )


@app.get("/api/admin/inference")
async def get_admin_inference(authorization: str | None = Header(default=None)) -> JSONResponse:
    _require_admin(authorization)
    return JSONResponse({"ok": True, "config": ACTIVE_CONFIG.admin_summary()})


@app.put("/api/admin/inference")
async def update_admin_inference(
    req: AdminInferenceUpdate,
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    global ACTIVE_CONFIG
    _require_admin(authorization)

    clean_url = ACTIVE_CONFIG.base_url
    if req.base_url.strip():
        try:
            clean_url = validate_inference_url(req.base_url, allow_private=_allow_private_urls())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    elif req.mode == "llama":
        raise HTTPException(status_code=400, detail="Cần nhập inference URL khi bật mode llama.")

    new_api_key = ACTIVE_CONFIG.api_key if req.api_key is None else req.api_key.strip()
    ACTIVE_CONFIG = InferenceConfig(
        mode=req.mode,
        base_url=clean_url,
        api_key=new_api_key,
        model=req.model.strip() or DEFAULT_INFERENCE_CONFIG.model,
        api_type=req.api_type,
        max_model_len=ACTIVE_CONFIG.max_model_len,
        temperature=ACTIVE_CONFIG.temperature,
        top_p=ACTIVE_CONFIG.top_p,
        top_k=ACTIVE_CONFIG.top_k,
        repetition_penalty=ACTIVE_CONFIG.repetition_penalty,
        max_tokens=ACTIVE_CONFIG.max_tokens,
    )
    _append_config_log("admin_ui", clean_url or "mock", new_api_key)
    return JSONResponse({"ok": True, "config": ACTIVE_CONFIG.admin_summary()})


@app.put("/api/feedback")
async def put_feedback(req: FeedbackRequest) -> JSONResponse:
    record = MessageFeedbackRecord(
        message_id=req.message_id,
        session_id=req.session_id,
        rating=req.rating,
        reason=req.reason,
        comment=req.comment,
    )
    try:
        saved = await asyncio.to_thread(CHAT_STORE.upsert_feedback, record)
    except FeedbackNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return JSONResponse({"ok": True, "feedback": saved})


@app.delete("/api/feedback/{message_id}")
async def delete_feedback(
    message_id: str,
    session_id: str = Query(..., min_length=1, max_length=128),
) -> JSONResponse:
    clean_message_id = message_id.strip()
    clean_session_id = session_id.strip()
    if not clean_message_id or not clean_session_id:
        raise HTTPException(status_code=400, detail="message_id and session_id cannot be blank.")
    deleted = await asyncio.to_thread(CHAT_STORE.delete_feedback, clean_message_id, clean_session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Feedback not found.")
    return JSONResponse({"ok": True, "deleted": True})


@app.get("/api/admin/feedback")
async def get_admin_feedback(
    days: int = Query(default=7),
    rating: Literal["all", "positive", "negative"] = Query(default="all"),
    limit: int = Query(default=50),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    _require_admin(authorization)
    summary = await asyncio.to_thread(
        CHAT_STORE.summarize_feedback,
        days=days,
        rating_filter=_parse_rating_filter(rating),
        recent_limit=limit,
    )
    return JSONResponse({"ok": True, "feedback": summary})


@app.get("/api/admin/feedback/export")
async def export_admin_feedback(
    days: int = Query(default=30),
    rating: Literal["all", "positive", "negative"] = Query(default="all"),
    limit: int = Query(default=5000),
    authorization: str | None = Header(default=None),
) -> Response:
    _require_admin(authorization)
    rows = await asyncio.to_thread(
        CHAT_STORE.export_feedback,
        days=days,
        rating_filter=_parse_rating_filter(rating),
        limit=limit,
    )
    body = "".join(f"{json.dumps(row, ensure_ascii=False)}\n" for row in rows)
    return Response(
        content=body,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="vimind-rlhf-feedback.jsonl"'},
    )


@app.get("/api/admin/traffic")
async def get_admin_traffic(
    days: int = Query(default=7),
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    _require_admin(authorization)
    clamped_days = max(1, min(30, days))
    storage_summary, cloudflare_summary = await asyncio.gather(
        asyncio.to_thread(CHAT_STORE.summarize, days=clamped_days),
        asyncio.to_thread(fetch_cloudflare_traffic, days=clamped_days),
    )
    return JSONResponse(
        {
            "ok": True,
            "storage": storage_summary,
            "cloudflare": cloudflare_summary,
        }
    )


@app.post("/api/admin/inference/start")
async def start_admin_inference(authorization: str | None = Header(default=None)) -> JSONResponse:
    _require_admin(authorization)
    token = os.getenv("VIMIND_MANAGER_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Set VIMIND_MANAGER_TOKEN on the ViMind API server.")

    try:
        async with httpx.AsyncClient(
            base_url="https://vimind-inference-manager.onrender.com",
            headers={"Authorization": f"Bearer {token}"},
            timeout=75,
        ) as client:
            # Render can return a gateway error while waking a sleeping service.
            response = await client.post("/start?rotate=true")
            if response.status_code in (502, 503, 504):
                await asyncio.sleep(2)
                response = await client.get("/status")
                current = response.json() if response.is_success else None
                if isinstance(current, dict) and current.get("status") == "idle":
                    response = await client.post("/start?rotate=true")
            if response.status_code == 409:
                response = await client.get("/status")
            if response.status_code in (401, 403):
                raise HTTPException(502, "The inference manager rejected the server credentials.")
            response.raise_for_status()
            payload = response.json()
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "The manager timed out. Test Connection before trying again.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Could not confirm the start request with the inference manager.") from exc

    status = payload.get("status") if isinstance(payload, dict) else None
    if status not in ("starting", "retrying", "ready", "stopping", "stop_failed", "failed"):
        raise HTTPException(502, "Could not confirm the session status. Try again.")
    return JSONResponse({"status": status}, status_code=response.status_code)


@app.post("/api/admin/inference/test")
async def test_admin_inference(
    req: AdminInferenceProbe,
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    _require_admin(authorization)
    target_url = req.base_url.strip() or ACTIVE_CONFIG.base_url
    try:
        clean_url = validate_inference_url(target_url, allow_private=_allow_private_urls())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    key = ACTIVE_CONFIG.api_key if req.api_key is None else req.api_key.strip()
    return JSONResponse(probe_llama_server(clean_url, api_key=key))


@app.post("/api/chat/completions")
async def chat_completions(req: ChatCompletionRequest) -> StreamingResponse:
    target_url = ACTIVE_CONFIG.base_url
    mode = ACTIVE_CONFIG.mode
    api_key = ACTIVE_CONFIG.api_key
    effective_model = ACTIVE_CONFIG.model if mode == "llama" else req.model
    session_id = req.session_id.strip() or str(uuid.uuid4())
    assistant_message_id = str(uuid.uuid4())

    cfg = InferenceConfig(
        mode=mode,
        base_url=target_url,
        api_key=api_key,
        model=effective_model,
        api_type=ACTIVE_CONFIG.api_type,
        max_model_len=ACTIVE_CONFIG.max_model_len,
        temperature=req.temperature,
        top_p=req.top_p,
        top_k=req.top_k,
        repetition_penalty=req.repetition_penalty,
        max_tokens=req.max_tokens,
    )
    msg_dicts = [m.model_dump() for m in req.messages]
    user_prompt = next(
        (m["content"] for m in reversed(msg_dicts) if m.get("role") == "user"),
        "",
    )

    async def event_stream():
        emitted_delta = False
        assistant_chunks: list[str] = []
        meta_info: dict[str, object] = {}
        final_backend: BackendKind = cfg.mode
        fallback_reason: str | None = None

        def _capture_and_enrich(item: dict) -> dict:
            nonlocal final_backend, fallback_reason
            item_type = item.get("type")
            if item_type == "delta":
                assistant_chunks.append(str(item.get("content") or ""))
                return item
            if item_type == "meta":
                enriched = {**item, "session_id": session_id, "message_id": assistant_message_id}
                meta_info.update(enriched)
                raw_backend = enriched.get("backend")
                if raw_backend in ("mock", "llama", "fallback", "error"):
                    final_backend = raw_backend
                if enriched.get("fallback_reason"):
                    fallback_reason = str(enriched["fallback_reason"])
                return enriched
            return item

        try:
            if cfg.mode == "llama":
                try:
                    trimmed_msgs, effective_max_tokens, context_trimmed = trim_messages_for_context(
                        msg_dicts,
                        max_model_len=cfg.max_model_len,
                        max_tokens=cfg.max_tokens,
                    )
                    llama_cfg = replace(cfg, max_tokens=effective_max_tokens)
                    async for item in stream_llama_completion(trimmed_msgs, llama_cfg):
                        if item.get("type") == "delta":
                            emitted_delta = True
                        elif item.get("type") == "meta" and context_trimmed:
                            item = {**item, "context_trimmed": True}
                        yield f"data: {json.dumps(_capture_and_enrich(item), ensure_ascii=False)}\n\n"
                    return
                except (ContextOverflowError, BadRequestError) as exc:
                    final_backend = "error"
                    fallback_reason = exc.__class__.__name__
                    message = (
                        str(exc)
                        if isinstance(exc, ContextOverflowError)
                        else "Your message or conversation is too long for the model context window. Please shorten it or start a new chat."
                    )
                    err_payload = {
                        "type": "error",
                        "message": message,
                    }
                    yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
                    return
                except Exception as exc:
                    if emitted_delta:
                        raise
                    fallback_reason = exc.__class__.__name__
                    final_backend = "fallback"
                    async for item in stream_mock_completion(msg_dicts, cfg):
                        if item.get("type") == "meta":
                            item = {
                                **item,
                                "backend": "fallback",
                                "fallback_reason": fallback_reason,
                            }
                        yield f"data: {json.dumps(_capture_and_enrich(item), ensure_ascii=False)}\n\n"
                    return
            async for item in stream_mock_completion(msg_dicts, cfg):
                yield f"data: {json.dumps(_capture_and_enrich(item), ensure_ascii=False)}\n\n"
        except Exception as exc:
            final_backend = "error"
            fallback_reason = exc.__class__.__name__
            err_payload = {
                "type": "error",
                "message": (
                    f"Không thể kết nối tới inference server ({exc.__class__.__name__}). "
                    "Hãy kiểm tra lại URL hoặc thử lại sau."
                ),
            }
            yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
        finally:
            try:
                raw_tokens = meta_info.get("tokens")
                raw_latency = meta_info.get("latency_ms")
                raw_tps = meta_info.get("tok_per_sec")
                record = ChatTurnRecord(
                    session_id=session_id,
                    model=str(meta_info.get("model") or effective_model),
                    backend=final_backend,
                    user_content=user_prompt,
                    assistant_content="".join(assistant_chunks),
                    assistant_message_id=assistant_message_id,
                    tokens=int(raw_tokens) if isinstance(raw_tokens, (int, float)) else None,
                    latency_ms=int(raw_latency) if isinstance(raw_latency, (int, float)) else None,
                    tok_per_sec=float(raw_tps) if isinstance(raw_tps, (int, float)) else None,
                    fallback_reason=fallback_reason,
                )
                await asyncio.to_thread(CHAT_STORE.record_turn, record)
            except Exception as store_exc:
                print(
                    f"[vimind] warn: failed to record chat turn ({store_exc.__class__.__name__}): {store_exc}",
                    file=sys.stderr,
                )
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    host = os.getenv("HOST", "0.0.0.0")
    uvicorn.run("web.server:app", host=host, port=port, reload=False)
