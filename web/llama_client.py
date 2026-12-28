"""Mock response generator and llama.cpp (llama-server) OpenAI-compatible client."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from typing import AsyncGenerator, Literal

from openai import AsyncOpenAI

_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")


@dataclass
class InferenceConfig:
    """Server-owned configuration for llama.cpp (llama-server) and mock mode."""

    mode: Literal["mock", "llama"] = "mock"
    base_url: str = "http://127.0.0.1:8000/v1"
    api_key: str = ""
    model: str = "vimind-176m"
    api_type: Literal["chat", "completions"] = "chat"
    max_model_len: int = 1024
    temperature: float = 0.6
    top_p: float = 0.9
    top_k: int = 40
    repetition_penalty: float = 1.15
    max_tokens: int = 256

    def public_summary(self) -> dict:
        """Return safe defaults without leaking base_url or api_key."""
        return {
            "mode": self.mode,
            "model": self.model,
            "api_type": self.api_type,
            "max_model_len": self.max_model_len,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            "repetition_penalty": self.repetition_penalty,
            "max_tokens": self.max_tokens,
        }

    def admin_summary(self) -> dict:
        """Return config for authenticated admin views (masks api_key)."""
        data = asdict(self)
        data["has_api_key"] = bool(data.pop("api_key"))
        return data


DEFAULT_INFERENCE_CONFIG = InferenceConfig()


def _is_disallowed_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, allow_private: bool) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _METADATA_NET:
        return True
    if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified or ip_obj.is_reserved:
        return True
    if not allow_private and (ip_obj.is_private or ip_obj.is_loopback):
        return True
    return False


def validate_inference_url(raw_url: str, *, allow_private: bool = False) -> str:
    """Validate and normalize an admin-supplied llama-server base URL (SSRF boundary)."""
    url = raw_url.strip().rstrip("/")
    if not url:
        raise ValueError("Inference URL không được để trống.")

    parsed = urllib.parse.urlparse(url)
    allowed_schemes = {"http", "https"} if allow_private else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        schemes_label = "http/https" if allow_private else "https"
        raise ValueError(f"Chỉ chấp nhận URL giao thức {schemes_label}.")
    if not parsed.hostname:
        raise ValueError("Inference URL thiếu hostname hợp lệ.")
    if parsed.username or parsed.password:
        raise ValueError("Không đặt username/password trực tiếp trong URL; hãy dùng API key.")

    hostname = parsed.hostname.lower()
    if hostname == "metadata.google.internal":
        raise ValueError("Hostname nội bộ/metadata bị chặn.")

    try:
        ip_literal = ipaddress.ip_address(hostname)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if _is_disallowed_ip(ip_literal, allow_private=allow_private):
            raise ValueError(f"Địa chỉ IP {ip_literal} không được phép làm inference URL.")
    else:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror:
            # Allow unresolved hostnames only when private dev URLs are disabled? Reject to fail closed.
            raise ValueError(f"Không thể phân giải hostname '{hostname}'.")
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str)
            except ValueError:
                continue
            if _is_disallowed_ip(resolved_ip, allow_private=allow_private):
                raise ValueError(f"Hostname '{hostname}' trỏ về IP bị chặn ({resolved_ip}).")

    return url


def _detect_device_label() -> str:
    """Return a fast, non-blocking runtime label."""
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
            return f"llama.cpp ({gpu_name})"
    except Exception:
        pass
    return "llama.cpp (CPU / OpenAI-compatible)"


def build_mock_reply(prompt: str, model: str = "vimind-176m") -> str:
    """Select a bilingual mock response based on user prompt intent."""
    p = prompt.lower().strip()

    if any(k in p for k in ["làm được gì", "cấu hình", "giới thiệu", "who are you", "what can you do", "vimind"]):
        return (
            "Chào bạn! Tôi là **ViMind** (`176M parameters`), mô hình ngôn ngữ nhỏ được huấn luyện từ đầu (from scratch), "
            "hiện đang chạy phản hồi **Mock Data** cho stack **llama.cpp (`llama-server`)**.\n\n"
            "Tôi được thiết kế để hỗ trợ các tác vụ:\n"
            "- Trả lời câu hỏi và giải thích kiến thức bằng tiếng Việt & tiếng Anh.\n"
            "- Viết, sửa lỗi và giải thích mã nguồn Python.\n"
            "- Giải các bài toán đại số, logic từng bước.\n"
            "- Kết nối tới `llama-server` (local hoặc cloud) qua API key do admin cấu hình.\n\n"
            f"Cấu hình mặc định hiện tại: model `{model}`, `max_model_len=1024`. "
            "Nhấn **Xem thông số llama.cpp** bên dưới để xem hướng dẫn kết nối."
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
            "> *(Mock response — sẵn sàng thay bằng output thực từ `vimind-176m` qua `llama-server`)*"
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
            "> *(Phản hồi giả lập cho dữ liệu `finemath-4plus` — sẵn sàng nối `llama-server`)*"
        )

    if re.search(r"^(hi|hello|chào|xin chào|hey)\b", p):
        return (
            "Xin chào! Mình là **ViMind**.\n\n"
            "Giao diện hiện đang chạy ở chế độ **Mock Data** để bạn trải nghiệm luồng chat, streaming và quản lý hội thoại. "
            "Khi bạn bật `llama-server` (local hoặc cloud), admin chỉ cần cấu hình URL và API key trong **Cài đặt** là dùng được ngay!"
        )

    is_english = bool(re.match(r"^[a-z0-9\s.,?!'\"()\-:;]+$", p))
    if is_english:
        return (
            f"You asked: *\"{prompt.strip()}\"*\n\n"
            "This is a **mock streaming response** from the ViMind Web UI. "
            f"The frontend and FastAPI gateway are unified for `llama.cpp` (`llama-server`, `model={model}`). "
            "An admin can configure the server URL and API key at runtime without redeploying the frontend.\n\n"
            "- **Context window:** `1024` tokens\n"
            "- **Inference stack:** `llama.cpp` (`llama-server` OpenAI-compatible API)"
        )

    return (
        f"Bạn vừa hỏi: *\"{prompt.strip()}\"*\n\n"
        "Hiện tại phản hồi này được tạo từ **Mock Data** để mô phỏng tốc độ stream và bố cục hội thoại của **ViMind**.\n\n"
        "Các thành phần đã sẵn sàng cho **llama.cpp (`llama-server`)**:\n"
        f"- **Model mặc định:** `{model}` (`176M` GGUF)\n"
        "- **Streaming protocol:** Server-Sent Events (SSE) chuẩn OpenAI `/v1/chat/completions`\n"
        "- **Tham số sampling:** `temperature=0.6`, `top_p=0.9`, `top_k=40`, `repeat_penalty=1.15`\n\n"
        "Bạn có thể thử hỏi về *Python code*, *giải toán*, hoặc bấm **Xem thông số llama.cpp** để xem chi tiết."
    )


async def stream_mock_completion(
    messages: list[dict[str, str]],
    config: InferenceConfig,
) -> AsyncGenerator[dict, None]:
    """Stream a mock response token-by-token via async generator."""
    last_user = next(
        (m.get("content", "") for m in reversed(messages) if m.get("role") == "user"),
        "",
    )
    reply = build_mock_reply(last_user, model=config.model)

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
    """Format conversation history into a prompt for /v1/completions."""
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


async def stream_llama_completion(
    messages: list[dict[str, str]],
    config: InferenceConfig,
) -> AsyncGenerator[dict, None]:
    """Forward chat or completion requests to a llama.cpp (llama-server) endpoint."""
    client = AsyncOpenAI(
        base_url=config.base_url,
        api_key=config.api_key or "EMPTY",
        timeout=120.0,
        max_retries=1,
    )
    t0 = time.perf_counter()
    token_count = 0

    extra_body = {
        "top_k": config.top_k,
        "repeat_penalty": config.repetition_penalty,
    }

    if config.api_type == "completions":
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
    else:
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

    elapsed = max(0.01, time.perf_counter() - t0)
    yield {
        "type": "meta",
        "backend": "llama",
        "model": config.model,
        "tokens": token_count,
        "latency_ms": round(elapsed * 1000),
        "tok_per_sec": round(token_count / elapsed, 1),
    }


def probe_llama_server(base_url: str, api_key: str = "", timeout: float = 1.5) -> dict:
    """Check whether a llama.cpp OpenAI-compatible server is reachable at base_url."""
    clean_url = base_url.rstrip("/")
    models_url = f"{clean_url}/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        req = urllib.request.Request(models_url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            models = [m.get("id") for m in payload.get("data", []) if isinstance(m, dict)]
            return {
                "reachable": True,
                "status": "online",
                "models": models,
                "message": "Đã kết nối thành công tới llama-server.",
            }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "reachable": False,
            "status": "offline",
            "models": [],
            "message": f"Chưa kết nối được tới llama-server ({exc.__class__.__name__}). Đang dùng Mock Data.",
        }


def get_inference_spec() -> dict:
    """Return public metadata describing the ViMind llama.cpp setup."""
    return {
        "device_label": _detect_device_label(),
        "default_config": DEFAULT_INFERENCE_CONFIG.public_summary(),
        "launch_command": (
            "llama-server \\\n"
            "  -m vimind-176m.gguf \\\n"
            "  -c 1024 \\\n"
            "  --host 127.0.0.1 \\\n"
            "  --port 8000 \\\n"
            "  --api-key \"$VIMIND_INFERENCE_API_KEY\""
        ),
    }
