"""FastAPI gateway serving the ViMind Web Chat UI and vLLM placeholder API."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from web.vllm_client import (
    DEFAULT_VLLM_CONFIG,
    VLLMConfig,
    get_placeholder_spec,
    probe_vllm_server,
    stream_mock_completion,
    stream_vllm_completion,
)

WEB_DIR = Path(__file__).resolve().parent
STATIC_DIR = WEB_DIR / "static"
ASSETS_DIR = WEB_DIR / "assets"

app = FastAPI(title="ViMind Web Chat", version="1.0.0")

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatCompletionRequest(BaseModel):
    messages: list[ChatMessage]
    model: str = DEFAULT_VLLM_CONFIG.model
    mode: Literal["mock", "vllm"] = "mock"
    base_url: str = DEFAULT_VLLM_CONFIG.base_url
    api_key: str = DEFAULT_VLLM_CONFIG.api_key
    api_type: Literal["chat", "completions"] = "chat"
    temperature: float = Field(default=DEFAULT_VLLM_CONFIG.temperature, ge=0.0, le=2.0)
    top_p: float = Field(default=DEFAULT_VLLM_CONFIG.top_p, ge=0.05, le=1.0)
    top_k: int = Field(default=DEFAULT_VLLM_CONFIG.top_k, ge=1, le=200)
    repetition_penalty: float = Field(default=DEFAULT_VLLM_CONFIG.repetition_penalty, ge=0.8, le=2.0)
    max_tokens: int = Field(default=DEFAULT_VLLM_CONFIG.max_tokens, ge=16, le=2048)


class VLLMProbeRequest(BaseModel):
    base_url: str = DEFAULT_VLLM_CONFIG.base_url


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> JSONResponse:
    spec = get_placeholder_spec()
    probe = probe_vllm_server(spec["default_config"]["base_url"], timeout=0.35)
    env_mode = os.getenv("VIMIND_BACKEND")
    effective_mode = env_mode or ("vllm" if probe["reachable"] else spec["default_config"]["mode"])
    return JSONResponse(
        {
            "ok": True,
            "app": "ViMind",
            "version": "v1.0",
            "mode": effective_mode,
            "vllm_online": probe["reachable"],
            "vllm_models": probe["models"],
            "device_label": spec["device_label"],
            "vllm_placeholder": spec["default_config"],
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
                    "id": "vimind-vllm-placeholder",
                    "name": "ViMind-vLLM",
                    "tag": "vLLM Placeholder",
                    "description": "OpenAI-compatible vLLM endpoint placeholder (127.0.0.1:8000/v1)",
                },
            ]
        }
    )


@app.post("/api/vllm/test")
async def test_vllm(req: VLLMProbeRequest) -> JSONResponse:
    return JSONResponse(probe_vllm_server(req.base_url))


@app.post("/api/chat/completions")
async def chat_completions(req: ChatCompletionRequest) -> StreamingResponse:
    cfg = VLLMConfig(
        mode=req.mode,
        base_url=req.base_url,
        api_key=req.api_key,
        model=req.model,
        api_type=req.api_type,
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
                stream_vllm_completion(msg_dicts, cfg)
                if cfg.mode == "vllm"
                else stream_mock_completion(msg_dicts, cfg)
            )
            async for item in generator:
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err_payload = {
                "type": "error",
                "message": (
                    f"Không thể kết nối tới vLLM tại {cfg.base_url}: {exc}. "
                    "Hãy kiểm tra server vLLM hoặc chuyển về Mock Data trong Cài đặt."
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
