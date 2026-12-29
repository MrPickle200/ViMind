"""Mock response generator and llama.cpp (llama-server) OpenAI-compatible client."""

from __future__ import annotations

import asyncio
import ipaddress
import math
import re
import socket
import time
import urllib.parse
from dataclasses import asdict, dataclass
from typing import AsyncGenerator, Literal

import httpx
from openai import AsyncOpenAI

_METADATA_NET = ipaddress.ip_network("169.254.0.0/16")
MAX_MESSAGE_CHARS = 4000
MAX_MESSAGES = 40


class ContextOverflowError(ValueError):
    """Raised when the required message(s) exceed the model context window."""


def estimate_tokens(text: str) -> int:
    """Conservatively estimate token count for bilingual/small-vocab BPE."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 3))


def estimate_messages_tokens(messages: list[dict[str, str]]) -> int:
    """Estimate total prompt tokens including per-message and chat template overhead."""
    return 8 + sum(estimate_tokens(m.get("content", "")) + 6 for m in messages)


def trim_messages_for_context(
    messages: list[dict[str, str]],
    *,
    max_model_len: int,
    max_tokens: int,
    min_output_tokens: int = 16,
) -> tuple[list[dict[str, str]], int, bool]:
    """Trim oldest non-system history so prompt + output fit within max_model_len."""
    system_msgs = [m for m in messages if m.get("role") == "system"]
    non_system = [m for m in messages if m.get("role") != "system"]

    if not non_system:
        prompt_tokens = estimate_messages_tokens(system_msgs)
        if prompt_tokens + min_output_tokens > max_model_len:
            raise ContextOverflowError(
                "Your message is too long for the model context window. Please shorten it and try again."
            )
        effective_max_tokens = min(max_tokens, max(min_output_tokens, max_model_len - prompt_tokens))
        return list(system_msgs), effective_max_tokens, effective_max_tokens < max_tokens

    latest_user_idx = max(
        (idx for idx, msg in enumerate(non_system) if msg.get("role") == "user"),
        default=len(non_system) - 1,
    )
    latest_user = non_system[latest_user_idx]

    if estimate_messages_tokens([latest_user]) + min_output_tokens > max_model_len:
        raise ContextOverflowError(
            "Your message is too long for the model context window. Please shorten it and try again."
        )

    kept_system = (
        list(system_msgs)
        if system_msgs
        and estimate_messages_tokens([*system_msgs, latest_user]) + min_output_tokens <= max_model_len
        else []
    )

    reserved_output = max(min_output_tokens, min(max_tokens, max_model_len // 2))
    input_budget = min(
        max_model_len - min_output_tokens,
        max(min_output_tokens, max_model_len - reserved_output),
    )

    kept_tail: list[dict[str, str]] = [latest_user]
    for msg in non_system[latest_user_idx + 1 :]:
        if estimate_messages_tokens([*kept_system, *kept_tail, msg]) <= input_budget:
            kept_tail.append(msg)
        else:
            break

    if estimate_messages_tokens([*kept_system, *kept_tail]) <= input_budget:
        for msg in reversed(non_system[:latest_user_idx]):
            candidate = [*kept_system, msg, *kept_tail]
            if estimate_messages_tokens(candidate) <= input_budget:
                kept_tail.insert(0, msg)
            else:
                break

    selected = [*kept_system, *kept_tail]
    prompt_tokens = estimate_messages_tokens(selected)
    effective_max_tokens = min(max_tokens, max(min_output_tokens, max_model_len - prompt_tokens))
    was_trimmed = len(selected) < len(messages) or effective_max_tokens < max_tokens
    return selected, effective_max_tokens, was_trimmed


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


def _is_vietnamese(text: str) -> bool:
    """Return True when the prompt contains Vietnamese diacritics or common keywords."""
    if re.search(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", text):
        return True
    return bool(re.search(r"\b(chao|xin chao|giai|phuong trinh|viet ham|toan|lam duoc|cau hinh|gioi thieu|ban co the)\b", text))


def build_mock_reply(prompt: str, model: str = "vimind-176m") -> str:
    """Select a bilingual mock response based on user prompt intent and language."""
    p = prompt.lower().strip()
    vi = _is_vietnamese(p)

    if any(k in p for k in ["làm được gì", "cấu hình", "giới thiệu", "who are you", "what can you do", "vimind"]):
        if vi:
            return (
                "Chào bạn! Tôi là **ViMind** (`176M parameters`), mô hình ngôn ngữ nhỏ được huấn luyện từ đầu (from scratch).\n\n"
                "Tôi được thiết kế để hỗ trợ các tác vụ:\n"
                "- Trả lời câu hỏi và giải thích kiến thức bằng tiếng Việt & tiếng Anh.\n"
                "- Viết, sửa lỗi và giải thích mã nguồn Python.\n"
                "- Giải các bài toán đại số, logic từng bước.\n\n"
                "Hãy gửi câu hỏi của bạn để bắt đầu nhé!"
            )
        return (
            "Hello! I'm **ViMind** (`176M parameters`), a compact language model trained from scratch.\n\n"
            "I'm designed to help with:\n"
            "- Answering questions and explaining concepts in English and Vietnamese.\n"
            "- Writing, debugging, and explaining Python code.\n"
            "- Solving algebra and logic problems step by step.\n\n"
            "Send a question anytime to get started!"
        )

    if any(k in p for k in ["binary search", "python", "code", "hàm", "thuật toán", "sort", "lập trình"]):
        if vi:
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
                "- Dùng `left + (right - left) // 2` là thói quen tốt để tránh tràn số ở các ngôn ngữ khác."
            )
        return (
            "Here is a Python implementation of **Binary Search** ($O(\\log n)$ time complexity):\n\n"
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
            "# Example\n"
            "nums = [2, 5, 8, 12, 16, 23, 38]\n"
            "print(binary_search(nums, 16))  # Output: 4\n"
            "```\n\n"
            "**How it works:**\n"
            "- Each iteration cuts the search space in half using the midpoint `mid`.\n"
            "- Using `left + (right - left) // 2` avoids integer overflow in fixed-width integer languages."
        )

    if any(k in p for k in ["3x + 7 = 22", "phương trình", "toán", "solve", "equation", "math", "tính"]):
        if vi:
            return (
                "Cùng giải phương trình bậc nhất từng bước nhé:\n\n"
                "**Đề bài:** `3x + 7 = 22`\n\n"
                "1. Trừ cả hai vế cho `7`:\n"
                "   `3x = 22 - 7`\n"
                "   `3x = 15`\n"
                "2. Chia cả hai vế cho `3`:\n"
                "   `x = 15 / 3`\n"
                "   `x = 5`\n\n"
                "**Kiểm tra lại:** `3(5) + 7 = 15 + 7 = 22` (chính xác!)."
            )
        return (
            "Let's solve this linear equation step by step:\n\n"
            "**Equation:** `3x + 7 = 22`\n\n"
            "1. Subtract `7` from both sides:\n"
            "   `3x = 22 - 7`\n"
            "   `3x = 15`\n"
            "2. Divide both sides by `3`:\n"
            "   `x = 15 / 3`\n"
            "   `x = 5`\n\n"
            "**Check:** `3(5) + 7 = 15 + 7 = 22` (correct!)."
        )

    if re.search(r"^(hi|hello|chào|xin chào|hey)\b", p):
        if vi:
            return (
                "Xin chào! Mình là **ViMind**.\n\n"
                "Mình có thể hỗ trợ giải thích kiến thức, viết code Python và giải toán từng bước. Bạn cần mình giúp gì hôm nay?"
            )
        return (
            "Hello! I'm **ViMind**.\n\n"
            "I can help explain concepts, write Python code, and solve math step by step. What would you like to ask today?"
        )

    if not vi:
        return (
            f"You asked: *\"{prompt.strip()}\"*\n\n"
            "I'm **ViMind** — a compact 176M bilingual language model. "
            "Try asking me to write Python code or solve a step-by-step math equation!"
        )

    return (
        f"Bạn vừa hỏi: *\"{prompt.strip()}\"*\n\n"
        "Tôi là **ViMind**. Hiện bạn đang dùng bản xem trước nhanh — hãy thử hỏi về *Python code* hoặc *giải toán* nhé!"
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


def probe_llama_server(base_url: str, api_key: str = "", timeout: float = 5.0) -> dict:
    """Check whether a llama.cpp OpenAI-compatible server is reachable at base_url."""
    clean_url = base_url.rstrip("/")
    models_url = f"{clean_url}/models"
    headers = {
        "Accept": "application/json",
        "User-Agent": "ViMind-Gateway/1.0",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        resp = httpx.get(
            models_url,
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
        )
        if resp.status_code >= 400:
            return {
                "reachable": False,
                "status": "offline",
                "models": [],
                "message": f"Inference server returned HTTP {resp.status_code}. Check URL, API key, or WAF rules.",
            }
        payload = resp.json()
        models = [m.get("id") for m in payload.get("data", []) if isinstance(m, dict)]
        return {
            "reachable": True,
            "status": "online",
            "models": models,
            "message": f"Connected to inference server ({len(models)} model(s) found).",
        }
    except (httpx.HTTPError, ValueError, OSError) as exc:
        return {
            "reachable": False,
            "status": "offline",
            "models": [],
            "message": f"Could not connect to inference server ({exc.__class__.__name__}).",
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
