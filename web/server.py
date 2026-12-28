"""FastAPI gateway serving the ViMind Web Chat UI and unified llama.cpp backend."""

from __future__ import annotations

import hmac
import json
import os
import sys
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from web.llama_client import (
    DEFAULT_INFERENCE_CONFIG,
    InferenceConfig,
    get_inference_spec,
    probe_llama_server,
    stream_llama_completion,
    stream_mock_completion,
    validate_inference_url,
)

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"
ASSETS_DIR = WEB_DIR / "assets"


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

app = FastAPI(title="ViMind Web Chat", version="1.0.0")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatCompletionRequest(BaseModel):
    messages: list[ChatMessage]
    model: str = DEFAULT_INFERENCE_CONFIG.model
    temperature: float = Field(default=DEFAULT_INFERENCE_CONFIG.temperature, ge=0.0, le=2.0)
    top_p: float = Field(default=DEFAULT_INFERENCE_CONFIG.top_p, ge=0.05, le=1.0)
    top_k: int = Field(default=DEFAULT_INFERENCE_CONFIG.top_k, ge=1, le=200)
    repetition_penalty: float = Field(default=DEFAULT_INFERENCE_CONFIG.repetition_penalty, ge=0.8, le=2.0)
    max_tokens: int = Field(default=DEFAULT_INFERENCE_CONFIG.max_tokens, ge=16, le=2048)


class AdminInferenceUpdate(BaseModel):
    mode: Literal["mock", "llama"] = "mock"
    base_url: str = ""
    api_key: str | None = None
    model: str = DEFAULT_INFERENCE_CONFIG.model
    api_type: Literal["chat", "completions"] = "chat"


class AdminInferenceProbe(BaseModel):
    base_url: str = ""
    api_key: str | None = None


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


@app.get("/api/health")
async def health() -> JSONResponse:
    spec = get_inference_spec()
    online = False
    models: list[str] = []
    if ACTIVE_CONFIG.mode == "llama" and ACTIVE_CONFIG.base_url:
        probe = probe_llama_server(ACTIVE_CONFIG.base_url, api_key=ACTIVE_CONFIG.api_key, timeout=0.5)
        online = probe["reachable"]
        models = probe["models"]
    return JSONResponse(
        {
            "ok": True,
            "app": "ViMind",
            "version": "v1.0",
            "mode": ACTIVE_CONFIG.mode,
            "inference_online": online,
            "inference_models": models,
            "model": ACTIVE_CONFIG.model,
            "device_label": spec["device_label"],
            "inference_defaults": ACTIVE_CONFIG.public_summary(),
            "launch_command": spec["launch_command"],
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
                    "tag": "Mock · Continual",
                    "description": "176M parameter model (Math + Python + Replay) — Mock response",
                },
                {
                    "id": "vimind-176m-pretrain",
                    "name": "ViMind-176M Base",
                    "tag": "Mock · Pretrain",
                    "description": "176M pretrained checkpoint (smollm-corpus) — Mock response",
                },
                {
                    "id": "vimind-llama-server",
                    "name": "ViMind (llama.cpp)",
                    "tag": "llama-server",
                    "description": "Unified llama.cpp OpenAI-compatible server configured by admin",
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
    return JSONResponse({"ok": True, "config": ACTIVE_CONFIG.admin_summary()})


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
    effective_model = ACTIVE_CONFIG.model if ACTIVE_CONFIG.mode == "llama" else req.model
    cfg = InferenceConfig(
        mode=ACTIVE_CONFIG.mode,
        base_url=ACTIVE_CONFIG.base_url,
        api_key=ACTIVE_CONFIG.api_key,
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

    async def event_stream():
        try:
            generator = (
                stream_llama_completion(msg_dicts, cfg)
                if cfg.mode == "llama"
                else stream_mock_completion(msg_dicts, cfg)
            )
            async for item in generator:
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err_payload = {
                "type": "error",
                "message": (
                    f"Không thể kết nối tới llama-server ({exc.__class__.__name__}). "
                    "Hãy kiểm tra server inference hoặc chuyển về Mock Data trong phần Admin."
                ),
            }
            yield f"data: {json.dumps(err_payload, ensure_ascii=False)}\n\n"
        finally:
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
