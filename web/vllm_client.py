"""Mock response generator and vLLM OpenAI-compatible placeholder client."""

from __future__ import annotations

import asyncio
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, asdict
from typing import AsyncGenerator, Literal

from openai import AsyncOpenAI


@dataclass
class VLLMConfig:
    """Configuration for the vLLM OpenAI-compatible client and sampling defaults."""

    mode: Literal["mock", "vllm"] = "mock"
    base_url: str = "http://127.0.0.1:8000/v1"
    api_key: str = "EMPTY"
    model: str = "vimind-176m-instruct"
    api_type: Literal["chat", "completions"] = "chat"
    max_model_len: int = 1024
    dtype: str = "float16"
    temperature: float = 0.6
    top_p: float = 0.9
    top_k: int = 40
    repetition_penalty: float = 1.15
    max_tokens: int = 256


DEFAULT_VLLM_CONFIG = VLLMConfig()


def _detect_device_label() -> str:
    """Return a fast, non-blocking hardware/runtime label without importing torch."""
    try:
        import subprocess

        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        gpu_name = res.stdout.strip().splitlines()[0] if res.returncode == 0 and res.stdout.strip() else ""
        if gpu_name:
            return f"GPU ({gpu_name} · vLLM Placeholder)"
    except Exception:
        pass
    return "GPU (CUDA · vLLM Placeholder)"


def build_mock_reply(prompt: str, model: str = "vimind-176m") -> str:
    """Select a rich bilingual mock response based on user prompt intent."""
    p = prompt.lower().strip()

    if any(k in p for k in ["làm được gì", "cấu hình", "giới thiệu", "who are you", "what can you do", "vimind"]):
        return (
            "Chào bạn! Tôi là **ViMind** (`176M parameters`), mô hình ngôn ngữ nhỏ được huấn luyện từ đầu (from scratch), "
            "hiện đang hiển thị phản hồi **Mock Data** với **vLLM placeholder backend**.\n\n"
            "Tôi được thiết kế để hỗ trợ các tác vụ:\n"
            "- Trả lời câu hỏi và giải thích kiến thức bằng tiếng Việt & tiếng Anh.\n"
            "- Viết, sửa lỗi và giải thích mã nguồn Python.\n"
            "- Giải các bài toán đại số, logic từng bước.\n"
            "- Kết nối trực tiếp tới vLLM OpenAI-compatible server khi bạn bật model thật.\n\n"
            f"Cấu hình placeholder hiện tại: model `{model}`, `max_model_len=1024`, `dtype=float16`. "
            "Hãy nhấn **Xem thông số vLLM** bên dưới để kiểm tra endpoint hoặc chuyển sang server vLLM thật nhé!"
        )

    if any(k in p for k in ["binary search", "python", "code", "hàm", "thuật toán", "sort", "lập trình"]):
        return (
            "Dưới đây là cài đặt thuật toán **Binary Search** bằng Python (độ phức tạp $O(\\log n)$):\n\n"
            "```python\n"
            "def binary_search(arr: list[int], target: int) -> int:\n"
            "    left, right = 0, len(arr) - 1\n"
            "    while left <= right:\n"
            "        mid = left + (right - left) // 2\n"
            "        if arr[mid] == target:\n"
            "            return mid\n"
            "        if arr[mid] < target:\n"
            "            left = mid + 1\n"
            "        else:\n"
            "            right = mid - 1\n"
            "    return -1\n"
            "\n"
            "# Ví dụ chạy thử\n"
            "nums = [2, 5, 8, 12, 16, 23, 38]\n"
            "print(binary_search(nums, 16))  # Output: 4\n"
            "```\n\n"
            "**Giải thích nhanh:**\n"
            "- Mỗi vòng lặp chia đôi không gian tìm kiếm dựa vào phần tử ở giữa `mid`.\n"
            "- Dùng `left + (right - left) // 2` là thói quen tốt để tránh tràn số ở các ngôn ngữ khác.\n\n"
            "> *(Mock response — sẵn sàng thay bằng output thực từ `vimind-176m` qua vLLM)*"
        )

    if any(k in p for k in ["3x + 7 = 22", "phương trình", "toán", "solve", "equation", "math", "tính"]):
        return (
            "Cùng giải phương trình bậc nhất từng bước nhé:\n\n"
            "**Đề bài:** `3x + 7 = 22`\n\n"
            "1. Trừ cả hai vế cho `7`:\n"
            "   `3x = 22 - 7`\n"
            "   `3x = 15`\n"
            "2. Chia cả hai vế cho `3`:\n"
            "   `x = 15 / 3`\n"
            "   `x = 5`\n\n"
            "**Kiểm tra lại:** `3(5) + 7 = 15 + 7 = 22` (chính xác!).\n\n"
            "> *(Phản hồi giả lập cho dữ liệu `finemath-4plus` — placeholder cho vLLM)*"
        )

    if re.search(r"^(hi|hello|chào|xin chào|hey)\b", p):
        return (
            "Xin chào! Mình là **ViMind**.\n\n"
            "Giao diện hiện đang chạy ở chế độ **Mock Data** để bạn trải nghiệm luồng chat, streaming và quản lý hội thoại. "
            "Khi bạn khởi chạy `vllm.entrypoints.openai.api_server` cho `vimind-176m`, chỉ cần mở **Cài đặt** và trỏ endpoint về `http://127.0.0.1:8000/v1` là dùng được ngay!"
        )

    is_english = bool(re.match(r"^[a-z0-9\s.,?!'\"()\-:;]+$", p))
    if is_english:
        return (
            f"You asked: *\"{prompt.strip()}\"*\n\n"
            "This is a **mock streaming response** from the ViMind Web UI. "
            f"The frontend and FastAPI gateway are already wired for `vLLM` (`model={model}`), "
            "so once you finish instruction tuning and launch `vllm serve`, you can switch from **Mock Mode** to **vLLM Server** in Settings without changing any UI code.\n\n"
            "- **Context window:** `1024` tokens\n"
            "- **Endpoint placeholder:** `http://127.0.0.1:8000/v1`"
        )

    return (
        f"Bạn vừa hỏi: *\"{prompt.strip()}\"*\n\n"
        "Hiện tại phản hồi này được tạo từ **Mock Data** để mô phỏng tốc độ stream và bố cục hội thoại của **ViMind**.\n\n"
        "Các thành phần đã được chuẩn bị sẵn cho bước tích hợp **vLLM**:\n"
        f"- **Model placeholder:** `{model}` (`176M` Llama-compatible)\n"
        "- **Streaming protocol:** Server-Sent Events (SSE) chuẩn OpenAI `/v1/chat/completions`\n"
        "- **Tham số sampling:** `temperature=0.6`, `top_p=0.9`, `top_k=40`, `repetition_penalty=1.15`\n\n"
        "Bạn có thể thử hỏi về *Python code*, *giải toán*, hoặc bấm **Xem thông số vLLM** để kiểm tra cấu hình kết nối!"
    )


async def stream_mock_completion(
    messages: list[dict[str, str]],
    config: VLLMConfig,
) -> AsyncGenerator[dict, None]:
    """Stream a mock response token-by-token via async generator."""
    last_user = next(
        (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
        "",
    )
    reply = build_mock_reply(last_user, model=config.model)

    # Split preserving whitespace/newlines so markdown formatting streams cleanly.
    chunks = re.findall(r"\S+\s*|\n+", reply)
    t0 = time.perf_counter()
    token_count = 0

    for chunk in chunks:
        await asyncio.sleep(0.022)
        token_count += max(1, len(chunk) // 4)
        yield {"type": "delta", "content": chunk}

    elapsed = max(0.05, time.perf_counter() - t0)
    yield {
        "type": "meta",
        "backend": "mock",
        "model": config.model,
        "tokens": token_count,
        "latency_ms": round(elapsed * 1000),
        "tok_per_sec": round(token_count / elapsed, 1),
    }


def _messages_to_raw_prompt(messages: list[dict[str, str]]) -> str:
    """Format conversation history into a prompt for base /v1/completions."""
    user_or_assistant = [m for m in messages if m.get("content", "").strip()]
    if len(user_or_assistant) == 1 and user_or_assistant[0].get("role") == "user":
        return user_or_assistant[0]["content"].strip()

    lines: list[str] = []
    for msg in user_or_assistant:
        role = msg.get("role", "user").capitalize()
        content = msg.get("content", "").strip()
        lines.append(f"{role}: {content}")
    lines.append("Assistant:")
    return "\n".join(lines)


async def stream_vllm_completion(
    messages: list[dict[str, str]],
    config: VLLMConfig,
) -> AsyncGenerator[dict, None]:
    """Forward chat or completion requests to a live vLLM OpenAI-compatible server."""
    client = AsyncOpenAI(base_url=config.base_url, api_key=config.api_key or "EMPTY")
    t0 = time.perf_counter()
    token_count = 0

    extra_body = {
        "top_k": config.top_k,
        "repetition_penalty": config.repetition_penalty,
    }

    async def _run_completions() -> AsyncGenerator[dict, None]:
        nonlocal token_count
        prompt = _messages_to_raw_prompt(messages)
        stream = await client.completions.create(
            model=config.model,
            prompt=prompt,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
            top_p=config.top_p,
            stop=["<|endoftext|>", "\nUser:"],
            extra_body=extra_body,
            stream=True,
        )
        async for event in stream:
            delta = event.choices[0].text if event.choices else ""
            if delta:
                token_count += 1
                yield {"type": "delta", "content": delta}

    if config.api_type == "completions":
        async for chunk in _run_completions():
            yield chunk
    else:
        try:
            stream = await client.chat.completions.create(
                model=config.model,
                messages=messages,  # type: ignore[arg-type]
                max_tokens=config.max_tokens,
                temperature=config.temperature,
                top_p=config.top_p,
                extra_body=extra_body,
                stream=True,
            )
            async for event in stream:
                delta = event.choices[0].delta.content if event.choices and event.choices[0].delta else ""
                if delta:
                    token_count += 1
                    yield {"type": "delta", "content": delta}
        except Exception as exc:
            if "chat_template" in str(exc).lower() or "chat template" in str(exc).lower():
                async for chunk in _run_completions():
                    yield chunk
            else:
                raise

    elapsed = max(0.01, time.perf_counter() - t0)
    yield {
        "type": "meta",
        "backend": "vllm",
        "model": config.model,
        "tokens": token_count,
        "latency_ms": round(elapsed * 1000),
        "tok_per_sec": round(token_count / elapsed, 1),
    }


def probe_vllm_server(base_url: str, timeout: float = 1.5) -> dict:
    """Check whether a vLLM OpenAI server is reachable at base_url."""
    clean_url = base_url.rstrip("/")
    models_url = f"{clean_url}/models"
    try:
        req = urllib.request.Request(models_url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            models = [m.get("id") for m in payload.get("data", []) if isinstance(m, dict)]
            return {
                "reachable": True,
                "status": "online",
                "endpoint": clean_url,
                "models": models,
                "message": "Đã kết nối thành công tới vLLM server.",
            }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "reachable": False,
            "status": "placeholder",
            "endpoint": clean_url,
            "models": [],
            "message": f"Chưa phát hiện vLLM server tại {clean_url} ({exc.__class__.__name__}). Đang dùng Mock Data placeholder.",
        }


def get_placeholder_spec() -> dict:
    """Return metadata describing the ViMind vLLM placeholder setup."""
    return {
        "device_label": _detect_device_label(),
        "default_config": asdict(DEFAULT_VLLM_CONFIG),
        "launch_command": (
            "python -m vllm.entrypoints.openai.api_server \\\n"
            "  --model MrPickle191/vimind \\\n"
            "  --served-model-name vimind-176m \\\n"
            "  --dtype float16 \\\n"
            "  --max-model-len 1024 \\\n"
            "  --port 8000"
        ),
    }
