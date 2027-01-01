#!/usr/bin/env python3
"""Isolated launch, doctor, drive, and cleanup harness for ViMind Web Chat (llama.cpp)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[4]
STATE_ROOT = Path("/tmp")
DEFAULT_EVIDENCE_ROOT = Path("/tmp/vimind-verify-evidence")
VERIFY_ADMIN_TOKEN = "vimind-verify-admin-token"


def _state_dir(run_id: str) -> Path:
    return STATE_ROOT / f"vimind-verify-{run_id}"


def _state_file(run_id: str) -> Path:
    return _state_dir(run_id) / "state.json"


def _evidence_dir(run_id: str, override: str | None) -> Path:
    return Path(override) if override else (DEFAULT_EVIDENCE_ROOT / run_id)


def _load_state(run_id: str) -> dict[str, Any]:
    path = _state_file(run_id)
    if not path.exists():
        raise SystemExit(f"No state file for run_id={run_id}: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_launch(args: argparse.Namespace) -> int:
    sdir = _state_dir(args.run_id)
    if _state_file(args.run_id).exists():
        existing = _load_state(args.run_id)
        if _pid_alive(int(existing["pid"])):
            raise SystemExit(
                f"run_id={args.run_id} already running with pid={existing['pid']} on port={existing['port']}"
            )
    sdir.mkdir(parents=True, exist_ok=True)
    log_path = sdir / "server.log"

    env = os.environ.copy()
    env["VIMIND_CORS_ORIGINS"] = "https://vimind.tech"
    env["VIMIND_INFERENCE_MODEL"] = "vimind-176m"
    env["VIMIND_INFERENCE_URL"] = ""
    env["VIMIND_INFERENCE_API_KEY"] = ""
    env["VIMIND_MANAGER_TOKEN"] = ""
    # Set to empty string (not pop) so _load_dotenv's setdefault() won't pull live creds from .env.
    env["SUPABASE_URL"] = ""
    env["SUPABASE_SERVICE_ROLE_KEY"] = ""
    env["CLOUDFLARE_API_TOKEN"] = ""
    env["CLOUDFLARE_ZONE_ID"] = ""
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(args.port)
    env["VIMIND_BACKEND"] = "mock"
    env["VIMIND_ADMIN_TOKEN"] = VERIFY_ADMIN_TOKEN
    env["VIMIND_ALLOW_LOCAL_ADMIN"] = "0"
    env["VIMIND_ALLOW_PRIVATE_INFERENCE_URL"] = "0"

    # Use a fresh store and config log. Never copy the checkout’s .env or chat history.
    web = sdir / "web"
    web.mkdir(exist_ok=True)
    for source in (REPO_ROOT / "web").glob("*.py"):
        shutil.copy2(source, web)
    for folder in ("static", "assets"):
        shutil.copytree(REPO_ROOT / "web" / folder, web / folder, dirs_exist_ok=True)
    env["VIMIND_AUTHOR_PATH"] = str(web / "data" / "author.json")
    env["PYTHONPATH"] = str(sdir)
    log_fh = log_path.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [sys.executable, str(web / "server.py")],
        cwd=str(sdir),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )

    base_url = f"http://127.0.0.1:{args.port}"
    deadline = time.monotonic() + args.timeout
    last_err = ""
    ready = False

    while time.monotonic() < deadline:
        if proc.poll() is not None:
            log_fh.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise SystemExit(f"Server exited early with code {proc.returncode}:\n{tail}")
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=1.5)
            if r.status_code == 200:
                body = r.json()
                if body.get("ok") is True and body.get("app") == "ViMind":
                    ready = True
                    break
                last_err = f"unexpected health body: {body}"
        except Exception as exc:
            last_err = repr(exc)
        time.sleep(0.25)

    log_fh.close()

    if not ready:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        raise SystemExit(f"Server failed to become ready at {base_url} within {args.timeout}s: {last_err}")

    state = {
        "run_id": args.run_id,
        "pid": proc.pid,
        "port": args.port,
        "base_url": base_url,
        "log_path": str(log_path),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_json(_state_file(args.run_id), state)
    print(json.dumps({"ok": True, **state}, ensure_ascii=False))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    state = _load_state(args.run_id)
    pid = int(state["pid"])
    base_url = state["base_url"]
    checks: dict[str, Any] = {}
    ok = True

    checks["pid_alive"] = _pid_alive(pid)
    if not checks["pid_alive"]:
        ok = False

    try:
        h = httpx.get(f"{base_url}/api/health", timeout=3.0)
        h_json = h.json() if h.status_code == 200 else {}
        checks["health"] = {
            "status": h.status_code,
            "ok": h_json.get("ok") is True and h_json.get("app") == "ViMind",
            "mode": h_json.get("mode"),
        }
        if not checks["health"]["ok"]:
            ok = False
    except Exception as exc:
        checks["health"] = {"ok": False, "error": repr(exc)}
        ok = False

    try:
        m = httpx.get(f"{base_url}/api/models", timeout=3.0)
        m_json = m.json() if m.status_code == 200 else {}
        models = m_json.get("models", [])
        checks["models"] = {"status": m.status_code, "count": len(models), "ok": len(models) > 0}
        if not checks["models"]["ok"]:
            ok = False
    except Exception as exc:
        checks["models"] = {"ok": False, "error": repr(exc)}
        ok = False

    try:
        idx = httpx.get(f"{base_url}/", timeout=3.0)
        checks["index"] = {
            "status": idx.status_code,
            "ok": idx.status_code == 200 and "ViMind" in idx.text,
        }
        if not checks["index"]["ok"]:
            ok = False
    except Exception as exc:
        checks["index"] = {"ok": False, "error": repr(exc)}
        ok = False

    print(json.dumps({"ok": ok, "run_id": args.run_id, "base_url": base_url, "checks": checks}, indent=2))
    return 0 if ok else 1


def _parse_sse(raw_text: str) -> tuple[list[dict[str, Any]], bool]:
    events: list[dict[str, Any]] = []
    saw_done = False
    for block in raw_text.split("\n\n"):
        line = block.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            saw_done = True
            continue
        events.append(json.loads(payload))
    return events, saw_done


def _drive_health_and_models(base_url: str, ev_dir: Path) -> dict[str, Any]:
    h = httpx.get(
        f"{base_url}/api/health",
        headers={"Origin": "https://vimind.tech"},
        timeout=5.0,
    )
    h_untrusted = httpx.get(
        f"{base_url}/api/health",
        headers={"Origin": "https://evil.example"},
        timeout=5.0,
    )
    m = httpx.get(f"{base_url}/api/models", timeout=5.0)
    h_body = h.json() if h.status_code == 200 else {}
    m_body = m.json() if m.status_code == 200 else {}
    model_ids = [item.get("id") for item in m_body.get("models", [])]
    no_secret_leak = (
        "base_url" not in h_body
        and "api_key" not in h_body
        and "launch_command" not in h_body
    )
    schema_ok = (
        h_body.get("ok") is True
        and h_body.get("app") == "ViMind"
        and h_body.get("version") == "v1.0"
        and h_body.get("mode") == "mock"
        and h_body.get("inference_online") is False
        and h_body.get("model") == "vimind-176m"
    )
    cors_ok = h.headers.get("access-control-allow-origin") == "https://vimind.tech"
    cors_untrusted_blocked = "access-control-allow-origin" not in {k.lower() for k in h_untrusted.headers}
    cors_preflight = httpx.options(
        f"{base_url}/api/feedback/probe",
        headers={
            "Origin": "https://vimind.tech",
            "Access-Control-Request-Method": "DELETE",
        },
        timeout=5.0,
    )
    cors_delete_preflight_ok = (
        cors_preflight.status_code == 200
        and cors_preflight.headers.get("access-control-allow-origin") == "https://vimind.tech"
        and "DELETE" in cors_preflight.headers.get("access-control-allow-methods", "")
    )
    models_post_405 = httpx.post(f"{base_url}/api/models", timeout=5.0).status_code == 405
    passed = (
        h.status_code == 200
        and schema_ok
        and no_secret_leak
        and cors_ok
        and cors_untrusted_blocked
        and cors_delete_preflight_ok
        and m.status_code == 200
        and {"vimind-176m", "vimind-176m-pretrain"}.issubset(model_ids)
        and models_post_405
    )
    record = {
        "feature": "health-and-models",
        "ok": passed,
        "health_status": h.status_code,
        "health_schema_ok": schema_ok,
        "no_secret_leak": no_secret_leak,
        "cors_origin": h.headers.get("access-control-allow-origin"),
        "cors_untrusted_blocked": cors_untrusted_blocked,
        "cors_delete_preflight_ok": cors_delete_preflight_ok,
        "models_post_405": models_post_405,
        "health": h_body,
        "models_status": m.status_code,
        "models": m_body,
    }
    _write_json(ev_dir / "health-and-models.json", record)
    return record


def _stream_sse_post(base_url: str, req_body: dict[str, Any]) -> tuple[int, str, str]:
    chunks: list[str] = []
    with httpx.stream("POST", f"{base_url}/api/chat/completions", json=req_body, timeout=30.0) as resp:
        status = resp.status_code
        content_type = resp.headers.get("content-type", "")
        for piece in resp.iter_text():
            chunks.append(piece)
    return status, content_type, "".join(chunks)


def _drive_mock_chat_sse(base_url: str, ev_dir: Path) -> dict[str, Any]:
    # Include spoofed mode/base_url/server_url/api_key to prove server ignores client overrides
    test_session_id = f"verify-sse-{int(time.time())}"
    req_body = {
        "messages": [{"role": "user", "content": "Solve 3x + 7 = 22 step by step."}],
        "model": "vimind-176m",
        "session_id": test_session_id,
        "mode": "llama",
        "base_url": "http://169.254.169.254/latest/meta-data",
        "server_url": "http://169.254.169.254/latest/meta-data",
        "api_key": "ignored-client-key",
        "temperature": 0.6,
        "top_p": 0.9,
        "top_k": 40,
        "repetition_penalty": 1.15,
        "max_tokens": 256,
    }
    status, content_type, raw_sse = _stream_sse_post(base_url, req_body)
    (ev_dir / "mock-chat-sse.sse.txt").write_text(raw_sse, encoding="utf-8")

    events, saw_done = _parse_sse(raw_sse)
    deltas = [e["content"] for e in events if e.get("type") == "delta"]
    metas = [e for e in events if e.get("type") == "meta"]
    full_reply = "".join(deltas)
    english_reply_ok = "Let's solve this linear equation step by step:" in full_reply and "x = 5" in full_reply
    session_id_echoed = bool(metas and metas[0].get("session_id") == test_session_id)
    message_id_present = bool(metas and isinstance(metas[0].get("message_id"), str) and metas[0]["message_id"].strip())

    # Also verify Vietnamese prompt still returns Vietnamese mock reply
    vi_session_id = f"verify-sse-vi-{int(time.time())}"
    vi_status, _, vi_raw_sse = _stream_sse_post(
        base_url,
        {
            "messages": [{"role": "user", "content": "Giải phương trình 3x + 7 = 22 từng bước."}],
            "model": "vimind-176m",
            "session_id": vi_session_id,
        },
    )
    vi_events, vi_saw_done = _parse_sse(vi_raw_sse)
    vi_reply = "".join(e["content"] for e in vi_events if e.get("type") == "delta")
    vi_metas = [e for e in vi_events if e.get("type") == "meta"]
    vietnamese_reply_ok = (
        vi_status == 200
        and vi_saw_done
        and bool(
            vi_metas
            and vi_metas[0].get("backend") == "mock"
            and vi_metas[0].get("session_id") == vi_session_id
            and vi_metas[0].get("message_id")
        )
        and "Cùng giải phương trình bậc nhất từng bước nhé:" in vi_reply
        and "x = 5" in vi_reply
    )

    invalid_messages = {
        "empty": [],
        "blank": [{"role": "user", "content": "  "}],
        "too_long": [{"role": "user", "content": "x" * 4001}],
        "too_many": req_body["messages"] * 41,
        "no_user": [{"role": "assistant", "content": "hello"}],
    }
    message_status = {
        label: httpx.post(f"{base_url}/api/chat/completions", json={"messages": messages}, timeout=5).status_code
        for label, messages in invalid_messages.items()
    }
    boundary_status, _, boundary_sse = _stream_sse_post(base_url, {
        "messages": req_body["messages"] * 39 + [{"role": "user", "content": "x" * 4000}],
        "max_tokens": 2048,
    })
    boundary_events, _ = _parse_sse(boundary_sse)
    boundary_ok = (
        boundary_status == 200
        and boundary_sse.rstrip().endswith("data: [DONE]")
        and any(event.get("type") == "delta" for event in boundary_events)
        and boundary_events[-1].get("type") == "meta"
        and boundary_events[-1].get("backend") == "mock"
        and bool(boundary_events[-1].get("session_id"))
        and bool(boundary_events[-1].get("message_id"))
    )
    (ev_dir / "mock-chat-sse.vi.txt").write_text(vi_raw_sse, encoding="utf-8")
    (ev_dir / "mock-chat-sse.boundary.txt").write_text(boundary_sse, encoding="utf-8")

    bad_req = {**req_body, "temperature": 9.9}
    bad_resp = httpx.post(f"{base_url}/api/chat/completions", json=bad_req, timeout=5.0)
    sampling_422 = {
        "temperature": bad_resp.status_code == 422,
        "top_p": httpx.post(
            f"{base_url}/api/chat/completions",
            json={"messages": req_body["messages"], "top_p": 0.01},
            timeout=5.0,
        ).status_code == 422,
        "top_k": httpx.post(
            f"{base_url}/api/chat/completions",
            json={"messages": req_body["messages"], "top_k": 0},
            timeout=5.0,
        ).status_code == 422,
        "repetition_penalty": httpx.post(
            f"{base_url}/api/chat/completions",
            json={"messages": req_body["messages"], "repetition_penalty": 0.5},
            timeout=5.0,
        ).status_code == 422,
        "max_tokens": httpx.post(
            f"{base_url}/api/chat/completions",
            json={"messages": req_body["messages"], "max_tokens": 8},
            timeout=5.0,
        ).status_code == 422,
    }

    above_max = httpx.post(
        f"{base_url}/api/chat/completions",
        json={"messages": req_body["messages"], "max_tokens": 2049},
        timeout=5.0,
    )
    client_override_ignored = bool(metas and metas[0].get("backend") == "mock")
    passed = (
        status == 200
        and "text/event-stream" in content_type
        and len(deltas) > 0
        and len(metas) == 1
        and client_override_ignored
        and session_id_echoed
        and message_id_present
        and saw_done
        and english_reply_ok
        and vietnamese_reply_ok
        and all(sampling_422.values())
        and all(code == 422 for code in message_status.values())
        and boundary_ok
        and above_max.status_code == 422
        and raw_sse.rstrip().endswith("data: [DONE]")
        and vi_raw_sse.rstrip().endswith("data: [DONE]")
    )
    record = {
        "feature": "mock-chat-sse",
        "ok": passed,
        "status": status,
        "content_type": content_type,
        "delta_count": len(deltas),
        "meta_count": len(metas),
        "meta": metas[0] if metas else None,
        "saw_done": saw_done,
        "session_id_echoed": session_id_echoed,
        "message_id_present": message_id_present,
        "client_override_ignored": client_override_ignored,
        "english_reply_ok": english_reply_ok,
        "vietnamese_reply_ok": vietnamese_reply_ok,
        "invalid_temperature_status": bad_resp.status_code,
        "sampling_bounds_422": sampling_422,
        "invalid_message_status": message_status,
        "boundary_status": boundary_status,
        "boundary_ok": boundary_ok,
        "above_max_tokens_status": above_max.status_code,
    }
    _write_json(ev_dir / "mock-chat-sse.json", record)
    return record


def _drive_admin_inference(base_url: str, ev_dir: Path, web: Path) -> dict[str, Any]:
    unauth = httpx.get(f"{base_url}/api/admin/inference", timeout=5.0)
    wrong = httpx.get(
        f"{base_url}/api/admin/inference",
        headers={"Authorization": "Bearer wrong-token"},
        timeout=5.0,
    )
    traffic_unauth = httpx.get(f"{base_url}/api/admin/traffic?days=7", timeout=5.0)
    traffic_wrong = httpx.get(
        f"{base_url}/api/admin/traffic?days=7",
        headers={"Authorization": "Bearer wrong-token"},
        timeout=5.0,
    )
    auth_hdr = {"Authorization": f"Bearer {VERIFY_ADMIN_TOKEN}"}
    wrong_hdr = {"Authorization": "Bearer wrong-token"}
    inference = f"{base_url}/api/admin/inference"
    put_wrong = httpx.put(inference, headers=wrong_hdr, json={"mode": "mock"})
    probe_wrong = httpx.post(f"{inference}/test", headers=wrong_hdr, json={})
    start_status = {
        label: httpx.post(f"{inference}/start", headers=headers).status_code
        for label, headers in (("missing", {}), ("wrong", wrong_hdr), ("no_manager", auth_hdr))
    }
    authed_get = httpx.get(f"{base_url}/api/admin/inference", headers=auth_hdr, timeout=5.0)
    ssrf_metadata = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "llama", "base_url": "http://169.254.169.254/latest/meta-data"},
        timeout=5.0,
    )
    ssrf_loopback = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "llama", "base_url": "http://127.0.0.1:8000/v1"},
        timeout=5.0,
    )
    ssrf_probe = httpx.post(
        f"{base_url}/api/admin/inference/test",
        headers=auth_hdr,
        json={"base_url": "https://127.0.0.1:19999/v1"},
        timeout=5.0,
    )
    put_unauth = httpx.put(f"{base_url}/api/admin/inference", json={"mode": "mock"}, timeout=5.0)
    probe_unauth = httpx.post(
        f"{base_url}/api/admin/inference/test",
        json={"base_url": "https://example.com/v1"},
        timeout=5.0,
    )
    empty_llama = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "llama", "base_url": ""},
        timeout=5.0,
    )
    ssrf_creds = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "llama", "base_url": "https://user:pass@example.com/v1"},
        timeout=5.0,
    )
    ssrf_gce = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "llama", "base_url": "https://metadata.google.internal/v1"},
        timeout=5.0,
    )
    removed_settings_resp = httpx.put(f"{base_url}/api/settings/inference", json={"server_url": ""}, timeout=5.0)
    removed_settings_ok = removed_settings_resp.status_code in (404, 405)

    config_log_path = web / "inference-config.log"
    log_offset = config_log_path.stat().st_size if config_log_path.exists() else 0

    # Verify non-empty key masking, preservation when omitted, and clearing with ""
    key_set = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "mock", "api_key": "verify-secret-123456"},
        timeout=5.0,
    )
    key_keep = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "mock"},
        timeout=5.0,
    )
    key_clear = httpx.put(
        f"{base_url}/api/admin/inference",
        headers=auth_hdr,
        json={"mode": "mock", "api_key": ""},
        timeout=5.0,
    )
    key_lifecycle_ok = (
        key_set.status_code == 200
        and key_set.json().get("config", {}).get("has_api_key") is True
        and "verify-secret-123456" not in key_set.text
        and key_keep.status_code == 200
        and key_keep.json().get("config", {}).get("has_api_key") is True
        and key_clear.status_code == 200
        and key_clear.json().get("config", {}).get("has_api_key") is False
    )

    new_log_text = ""
    if config_log_path.exists():
        with config_log_path.open("r", encoding="utf-8", errors="replace") as fh:
            fh.seek(log_offset)
            new_log_text = fh.read()
    admin_log_ok = (
        "source=admin_ui" in new_log_text
        and "****3456" in new_log_text
        and "verify-secret-123456" not in new_log_text
    )

    traffic_resp = httpx.get(f"{base_url}/api/admin/traffic?days=7", headers=auth_hdr, timeout=5.0)
    traffic_body = traffic_resp.json() if traffic_resp.status_code == 200 else {}
    storage = traffic_body.get("storage", {})
    cf = traffic_body.get("cloudflare", {})
    feedback_unauth = httpx.get(f"{base_url}/api/admin/feedback?days=7", timeout=5.0)
    feedback_wrong = httpx.get(
        f"{base_url}/api/admin/feedback?days=7",
        headers={"Authorization": "Bearer wrong-token"},
        timeout=5.0,
    )
    export_unauth = httpx.get(f"{base_url}/api/admin/feedback/export?days=30", timeout=5.0)
    export_wrong = httpx.get(
        f"{base_url}/api/admin/feedback/export?days=30",
        headers={"Authorization": "Bearer wrong-token"},
        timeout=5.0,
    )
    feedback_authed = httpx.get(f"{base_url}/api/admin/feedback?days=7&rating=all", headers=auth_hdr, timeout=5.0)
    feedback_body = feedback_authed.json().get("feedback", {}) if feedback_authed.status_code == 200 else {}
    export_authed = httpx.get(f"{base_url}/api/admin/feedback/export?days=30", headers=auth_hdr, timeout=5.0)
    feedback_admin_ok = (
        feedback_unauth.status_code == 401
        and feedback_wrong.status_code == 403
        and export_unauth.status_code == 401
        and export_wrong.status_code == 403
        and feedback_authed.status_code == 200
        and feedback_body.get("backend") == "sqlite"
        and isinstance(feedback_body.get("recent_feedback"), list)
        and export_authed.status_code == 200
        and "application/x-ndjson" in export_authed.headers.get("content-type", "")
    )
    recent_turns = storage.get("recent_turns") if isinstance(storage.get("recent_turns"), list) else []
    traffic_ok = (
        traffic_resp.status_code == 200
        and traffic_body.get("ok") is True
        and storage.get("backend") == "sqlite"
        and isinstance(storage.get("total_sessions"), int)
        and isinstance(storage.get("total_messages"), int)
        and isinstance(storage.get("recent_turns"), list)
        and all("rating" in turn for turn in recent_turns)
        and cf.get("configured") is False
    )

    get_cfg = authed_get.json().get("config", {}) if authed_get.status_code == 200 else {}
    masks_key = "api_key" not in get_cfg and "has_api_key" in get_cfg

    passed = (
        unauth.status_code == 401
        and wrong.status_code == 403
        and traffic_unauth.status_code == 401
        and traffic_wrong.status_code == 403
        and put_unauth.status_code == 401
        and probe_unauth.status_code == 401
        and put_wrong.status_code == probe_wrong.status_code == 403
        and start_status == {"missing": 401, "wrong": 403, "no_manager": 503}
        and removed_settings_ok
        and authed_get.status_code == 200
        and masks_key
        and key_lifecycle_ok
        and admin_log_ok
        and traffic_ok
        and feedback_admin_ok
        and empty_llama.status_code == 400
        and ssrf_metadata.status_code == 400
        and ssrf_loopback.status_code == 400
        and ssrf_probe.status_code == 400
        and ssrf_creds.status_code == 400
        and ssrf_gce.status_code == 400
    )
    record = {
        "feature": "admin-inference",
        "ok": passed,
        "unauth_status": unauth.status_code,
        "wrong_token_status": wrong.status_code,
        "traffic_unauth_status": traffic_unauth.status_code,
        "traffic_wrong_status": traffic_wrong.status_code,
        "put_unauth_status": put_unauth.status_code,
        "probe_unauth_status": probe_unauth.status_code,
        "put_wrong_status": put_wrong.status_code,
        "probe_wrong_status": probe_wrong.status_code,
        "start_status": start_status,
        "removed_settings_inference_status": removed_settings_resp.status_code,
        "authed_get_status": authed_get.status_code,
        "masks_api_key": masks_key,
        "key_lifecycle_ok": key_lifecycle_ok,
        "admin_log_ok": admin_log_ok,
        "traffic_ok": traffic_ok,
        "feedback_admin_ok": feedback_admin_ok,
        "traffic_storage_backend": storage.get("backend"),
        "traffic_cloudflare_configured": cf.get("configured"),
        "empty_llama_status": empty_llama.status_code,
        "ssrf_metadata_status": ssrf_metadata.status_code,
        "ssrf_loopback_status": ssrf_loopback.status_code,
        "ssrf_probe_status": ssrf_probe.status_code,
        "ssrf_creds_status": ssrf_creds.status_code,
        "ssrf_gce_status": ssrf_gce.status_code,
    }
    _write_json(ev_dir / "admin-inference.json", record)
    return record


def _drive_rlhf_feedback(base_url: str, ev_dir: Path) -> dict[str, Any]:
    auth_hdr = {"Authorization": f"Bearer {VERIFY_ADMIN_TOKEN}"}
    sid = f"verify-rlhf-{int(time.time())}"
    prompt = "Explain Python list comprehensions briefly."
    status, _, raw_sse = _stream_sse_post(
        base_url,
        {"messages": [{"role": "user", "content": prompt}], "model": "vimind-176m", "session_id": sid},
    )
    events, saw_done = _parse_sse(raw_sse)
    metas = [e for e in events if e.get("type") == "meta"]
    msg_id = str(metas[0].get("message_id") or "") if metas else ""
    sse_message_id_ok = status == 200 and saw_done and bool(msg_id) and metas[0].get("session_id") == sid

    create_resp = httpx.put(
        f"{base_url}/api/feedback",
        json={"message_id": msg_id, "session_id": sid, "rating": 1, "model": "spoofed", "backend": "llama"},
        timeout=5.0,
    )
    created = create_resp.json().get("feedback", {}) if create_resp.status_code == 200 else {}
    upsert_create_ok = create_resp.status_code == 200 and created.get("rating") == 1
    spoof_ignored_ok = created.get("model") == "vimind-176m" and created.get("backend") == "mock"

    time.sleep(0.02)
    update_resp = httpx.put(
        f"{base_url}/api/feedback",
        json={
            "message_id": msg_id,
            "session_id": sid,
            "rating": -1,
            "reason": "incomplete",
            "comment": "  Needs an example  ",
            "model": "spoofed-2",
            "backend": "error",
        },
        timeout=5.0,
    )
    updated = update_resp.json().get("feedback", {}) if update_resp.status_code == 200 else {}
    upsert_update_idempotent_ok = (
        update_resp.status_code == 200
        and updated.get("rating") == -1
        and updated.get("reason") == "incomplete"
        and updated.get("comment") == "Needs an example"
        and updated.get("created_at") == created.get("created_at")
        and updated.get("updated_at", "") >= created.get("updated_at", "")
    )
    spoof_ignored_ok = spoof_ignored_ok and updated.get("model") == "vimind-176m" and updated.get("backend") == "mock"

    not_found_missing = httpx.put(
        f"{base_url}/api/feedback",
        json={"message_id": "missing-id", "session_id": sid, "rating": 1},
        timeout=5.0,
    ).status_code
    not_found_wrong_session = httpx.put(
        f"{base_url}/api/feedback",
        json={"message_id": msg_id, "session_id": "wrong-session", "rating": 1},
        timeout=5.0,
    ).status_code
    not_found_404_ok = not_found_missing == 404 and not_found_wrong_session == 404

    val_codes = [
        httpx.put(
            f"{base_url}/api/feedback",
            json={"message_id": msg_id, "session_id": sid, "rating": 0},
            timeout=5.0,
        ).status_code,
        httpx.put(
            f"{base_url}/api/feedback",
            json={"message_id": msg_id, "session_id": sid, "rating": -1, "reason": "invalid"},
            timeout=5.0,
        ).status_code,
        httpx.put(
            f"{base_url}/api/feedback",
            json={"message_id": "  ", "session_id": sid, "rating": 1},
            timeout=5.0,
        ).status_code,
        httpx.put(
            f"{base_url}/api/feedback",
            json={"message_id": msg_id, "session_id": sid, "rating": -1, "comment": "x" * 1001},
            timeout=5.0,
        ).status_code,
    ]
    validation_422_ok = all(code == 422 for code in val_codes)

    unauth_fb = httpx.get(f"{base_url}/api/admin/feedback", timeout=5.0).status_code
    wrong_fb = httpx.get(f"{base_url}/api/admin/feedback", headers={"Authorization": "Bearer wrong"}, timeout=5.0).status_code
    unauth_exp = httpx.get(f"{base_url}/api/admin/feedback/export", timeout=5.0).status_code
    admin_auth_ok = unauth_fb == 401 and wrong_fb == 403 and unauth_exp == 401

    sum_all = httpx.get(f"{base_url}/api/admin/feedback?days=7&rating=all", headers=auth_hdr, timeout=5.0)
    sum_all_fb = sum_all.json().get("feedback", {}) if sum_all.status_code == 200 else {}
    sum_pos = httpx.get(f"{base_url}/api/admin/feedback?days=7&rating=positive", headers=auth_hdr, timeout=5.0)
    sum_pos_fb = sum_pos.json().get("feedback", {}) if sum_pos.status_code == 200 else {}
    sum_neg = httpx.get(f"{base_url}/api/admin/feedback?days=7&rating=negative", headers=auth_hdr, timeout=5.0)
    sum_neg_fb = sum_neg.json().get("feedback", {}) if sum_neg.status_code == 200 else {}
    matching_items = [item for item in sum_all_fb.get("recent_feedback", []) if item.get("message_id") == msg_id]
    admin_summary_ok = (
        sum_all.status_code == 200
        and sum_all_fb.get("backend") == "sqlite"
        and bool(matching_items)
        and matching_items[0].get("user_preview") == prompt
        and matching_items[0].get("comment") == "Needs an example"
        and sum_all_fb.get("by_reason", {}).get("incomplete", 0) >= 1
    )
    admin_filter_ok = (
        sum_pos.status_code == 200
        and sum_neg.status_code == 200
        and all(item.get("message_id") != msg_id for item in sum_pos_fb.get("recent_feedback", []))
        and any(item.get("message_id") == msg_id for item in sum_neg_fb.get("recent_feedback", []))
    )

    exp_resp = httpx.get(f"{base_url}/api/admin/feedback/export?days=30&rating=negative", headers=auth_hdr, timeout=5.0)
    (ev_dir / "rlhf-feedback.jsonl").write_text(exp_resp.text, encoding="utf-8")
    exp_rows = [json.loads(line) for line in exp_resp.text.splitlines() if line.strip()]
    exp_match = [row for row in exp_rows if row.get("message_id") == msg_id]
    export_jsonl_ok = (
        exp_resp.status_code == 200
        and "application/x-ndjson" in exp_resp.headers.get("content-type", "")
        and "vimind-rlhf-feedback.jsonl" in exp_resp.headers.get("content-disposition", "")
        and bool(exp_match)
        and exp_match[0].get("prompt") == prompt
        and bool(exp_match[0].get("response"))
        and exp_match[0].get("rating") == -1
        and exp_match[0].get("reason") == "incomplete"
        and exp_match[0].get("comment") == "Needs an example"
    )

    traffic_resp = httpx.get(f"{base_url}/api/admin/traffic?days=7", headers=auth_hdr, timeout=5.0)
    turns = traffic_resp.json().get("storage", {}).get("recent_turns", []) if traffic_resp.status_code == 200 else []
    target_turn = [t for t in turns if t.get("id") == msg_id]
    traffic_rating_ok = bool(target_turn) and target_turn[0].get("rating") == -1

    del_mismatch = httpx.delete(
        f"{base_url}/api/feedback/{msg_id}",
        params={"session_id": "wrong-session"},
        timeout=5.0,
    ).status_code
    del_ok = httpx.delete(
        f"{base_url}/api/feedback/{msg_id}",
        params={"session_id": sid},
        timeout=5.0,
    )
    del_repeat = httpx.delete(
        f"{base_url}/api/feedback/{msg_id}",
        params={"session_id": sid},
        timeout=5.0,
    ).status_code
    delete_lifecycle_ok = (
        del_mismatch == 404
        and del_ok.status_code == 200
        and del_ok.json() == {"ok": True, "deleted": True}
        and del_repeat == 404
    )

    passed = all([
        sse_message_id_ok,
        upsert_create_ok,
        upsert_update_idempotent_ok,
        spoof_ignored_ok,
        not_found_404_ok,
        validation_422_ok,
        admin_auth_ok,
        admin_summary_ok,
        admin_filter_ok,
        export_jsonl_ok,
        traffic_rating_ok,
        delete_lifecycle_ok,
    ])
    record = {
        "feature": "rlhf-feedback",
        "ok": passed,
        "sse_message_id_ok": sse_message_id_ok,
        "upsert_create_ok": upsert_create_ok,
        "upsert_update_idempotent_ok": upsert_update_idempotent_ok,
        "spoof_ignored_ok": spoof_ignored_ok,
        "not_found_404_ok": not_found_404_ok,
        "validation_422_ok": validation_422_ok,
        "admin_auth_ok": admin_auth_ok,
        "admin_summary_ok": admin_summary_ok,
        "admin_filter_ok": admin_filter_ok,
        "export_jsonl_ok": export_jsonl_ok,
        "traffic_rating_ok": traffic_rating_ok,
        "delete_lifecycle_ok": delete_lifecycle_ok,
    }
    _write_json(ev_dir / "rlhf-feedback.json", record)
    return record


def _pages_build() -> dict[str, bool]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for folder in ("static", "assets"):
            shutil.copytree(REPO_ROOT / "web" / folder, root / folder)
        script = shutil.copy2(REPO_ROOT / "web/build_pages.sh", root)
        api = "https://api.example.invalid"
        subprocess.run(["bash", script], check=True, stdout=subprocess.PIPE,
                       env={**os.environ, "VIMIND_API_BASE": api})
        dist = root / "dist"
        headers = (dist / "_headers").read_text()
        checks = {}
        for path in ("index.html", "admin.html", "admin/index.html", "about/index.html"):
            html = (dist / path).read_text()
            injection = html.find(f'window.VIMIND_API_BASE = "{api}"')
            assets = ["author.js"] if path.startswith("about") else ["app.js", "styles.css"]
            checks[path] = 0 <= injection < html.find(f"/static/{assets[0]}")
            if path.startswith("admin"):
                assets.append("admin.js")
            for asset in assets:
                digest = hashlib.sha256((dist / "static" / asset).read_bytes()).hexdigest()[:10]
                checks[path] &= f"/static/{asset}?v={digest}" in html
        checks["headers"] = all(
            f"\n{route}\n  Cache-Control: no-cache" in "\n" + headers
            for route in ("/", "/index.html", "/admin", "/admin/", "/admin.html", "/admin/index.html")
        )
        return checks


def _drive_static_assets(base_url: str, ev_dir: Path) -> dict[str, Any]:
    targets = {
        "/": (
            "text/html",
            [
                '<html lang="en" data-theme="light">',
                "What would you like to ask today?",
                "chat-input",
                "send-btn",
                "theme-toggle-btn",
                "settings-modal",
            ],
        ),
        "/admin": (
            "text/html",
            [
                "admin-panel",
                "admin-auth-form",
                "admin-token-input",
                "admin-inference-form",
                "admin-inf-start-btn",
                "admin-traffic-card",
                "admin-recent-turns-body",
                "<th>Rating</th>",
                "admin-feedback-card",
                "admin-feedback-rating",
                "admin-feedback-export-btn",
                "admin-feedback-body",
                "/static/admin.js",
            ],
        ),
        "/static/app.js": (
            "javascript",
            [
                "ViMindTheme",
                "/api/chat/completions",
                "streamAssistantReply",
                "VIMIND_API_BASE",
                "session_id",
                "/api/feedback",
                "feedback-panel",
                "feedback-btn",
                "data-feedback",
            ],
        ),
        "/static/admin.js": (
            "javascript",
            [
                "/api/admin/inference/start",
                "/api/admin/traffic",
                "/api/admin/feedback",
                "/api/admin/feedback/export",
                "rating-badge",
                "vimind_admin_token",
            ],
        ),
        "/about": ("text/html", ["author.js", "author.css", "theme.js", "surface"]),
        "/static/theme.js": ("javascript", ["vimind_chat_state_v1"]),
        "/static/theme.css": ("text/css", ["--bg-main"]),
        "/static/author.js": ("javascript", ["/api/author"]),
        "/static/author.css": ("text/css", ["theme.css"]),
        "/static/styles.css": ("text/css", ["theme.css"]),
        "/assets/demo.gif": ("image/gif", []),
        "/assets/icon.png": ("image/png", []),
    }
    targets["/admin/"] = targets["/admin"]
    forbidden_on_index = [
        "admin-inf-start-btn",
        "llama.cpp",
        "llama-server",
        "vllm",
        "inference-modal",
        "device-status-pill",
        "setting-admin-token",
        "window.VIMIND_API_BASE",
        "admin-panel",
        "admin-token-input",
        "attach-btn",
        "file-input",
        "attachment-badge",
        "mic-btn",
        "chat-history-list",
        "setting-server-url",
        "setting-server-api-key",
    ]
    forbidden_on_app_js = [
        "/api/settings/inference",
        "setting-server-url",
        "setting-server-api-key",
    ]
    results: dict[str, Any] = {}
    all_ok = True
    for path, (expected_ct, markers) in targets.items():
        r = httpx.get(f"{base_url}{path}", timeout=5.0)
        ct = r.headers.get("content-type", "")
        text = r.text if "image/" not in expected_ct else ""
        missing = [m for m in markers if m not in text]
        leaked: list[str] = []
        if path == "/":
            leaked = [m for m in forbidden_on_index if m.lower() in text.lower()]
        elif path == "/static/app.js":
            leaked = [m for m in forbidden_on_app_js if m.lower() in text.lower()]
        item_ok = r.status_code == 200 and expected_ct in ct and not missing and not leaked and len(r.content) > 0
        if not item_ok:
            all_ok = False
        results[path] = {
            "status": r.status_code,
            "content_type": ct,
            "bytes": len(r.content),
            "missing_markers": missing,
            "leaked_markers": leaked,
            "ok": item_ok,
        }
    missing_js_404 = httpx.get(f"{base_url}/static/does-not-exist.js", timeout=5.0).status_code == 404
    missing_asset_404 = httpx.get(f"{base_url}/assets/missing.png", timeout=5.0).status_code == 404
    pages = _pages_build()
    if not (missing_js_404 and missing_asset_404 and all(pages.values())):
        all_ok = False
    record = {
        "feature": "static-assets",
        "ok": all_ok,
        "assets": results,
        "pages": pages,
        "missing_js_404": missing_js_404,
        "missing_asset_404": missing_asset_404,
    }
    _write_json(ev_dir / "static-assets.json", record)
    return record


def _drive_browser_ui(base_url: str, ev_dir: Path) -> dict[str, Any]:
    from playwright.sync_api import sync_playwright

    console_errors: list[str] = []
    page_errors: list[str] = []
    screenshots: dict[str, str] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=True)
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        context.route("https://api.github.com/repos/MrPickle200/ViMind",
                      lambda route: route.fulfill(json={"stargazers_count": 0}))
        page.goto(base_url, wait_until="networkidle", timeout=15000)
        page.locator("#welcome-view").wait_for(state="visible", timeout=5000)
        stars = page.locator('a.github-stars[href="https://github.com/MrPickle200/ViMind"]')
        stars.filter(has_text="★ 0").wait_for(timeout=5000)
        page.wait_for_function("() => document.querySelector('.hero-wave').getCurrentTime() > 0.1")
        initial_lang = page.evaluate("document.documentElement.lang")
        welcome_text = page.locator(".hero-title").inner_text().strip()
        initial_theme = page.evaluate("document.documentElement.getAttribute('data-theme')")

        removed_selectors = [
            "#attach-btn",
            "#file-input",
            "#attachment-badge",
            "#mic-btn",
            "#chat-history-list",
            "#setting-server-url",
            "#setting-server-api-key",
        ]
        removed_absent = all(page.locator(sel).count() == 0 for sel in removed_selectors)

        shot_light = ev_dir / "ui-welcome-light.png"
        page.screenshot(path=str(shot_light), full_page=False)
        screenshots["welcome_light"] = str(shot_light)

        page.locator("#theme-toggle-btn").click()
        toggled_theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
        shot_dark = ev_dir / "ui-welcome-dark.png"
        page.screenshot(path=str(shot_dark), full_page=False)
        screenshots["welcome_dark"] = str(shot_dark)
        page.locator("#theme-toggle-btn").click()
        restored_theme = page.evaluate("document.documentElement.getAttribute('data-theme')")

        composer = page.locator("#chat-input")
        counter = page.locator("#char-counter")
        counter_ok = True
        for length, style in ((3199, "hidden"), (3200, ""), (3600, "near-limit"), (4001, "at-limit")):
            composer.fill("x" * length)
            actual = min(length, 4000)
            counter_ok &= len(composer.input_value()) == actual
            counter_ok &= counter.is_visible() == (actual >= 3200)
            if actual >= 3200:
                counter_ok &= counter.inner_text() == f"{actual:,}/4,000"
            if style:
                counter_ok &= style in counter.get_attribute("class").split()
        token_cap_ok = page.locator("#setting-max-tokens").get_attribute("max") == "768"
        prompt = "Solve 3x + 7 = 22 step by step."
        page.locator("#chat-input").fill(prompt)
        page.locator("#send-btn").click()
        page.locator(".msg-assistant-body").first.wait_for(state="visible", timeout=10000)
        page.wait_for_function(
            """() => {
                const body = document.querySelector('.msg-assistant-body');
                const cursor = document.querySelector('.typing-cursor');
                return body && body.innerText.includes('x = 5') && !cursor;
            }""",
            timeout=25000,
        )
        assistant_text = page.locator(".msg-assistant-body").first.inner_text()
        english_stream_ok = "Let's solve this linear equation step by step:" in assistant_text and "x = 5" in assistant_text
        shot_chat = ev_dir / "ui-chat-streamed.png"
        page.screenshot(path=str(shot_chat), full_page=False)
        screenshots["chat_streamed"] = str(shot_chat)

        up_btn = page.locator('.msg-row.assistant [data-feedback="up"]').first
        down_btn = page.locator('.msg-row.assistant [data-feedback="down"]').first
        with page.expect_response(lambda r: r.url.endswith("/api/feedback") and r.request.method == "PUT") as fb_up:
            up_btn.click()
        fb_up_ok = fb_up.value.status == 200
        page.wait_for_function(
            "() => document.querySelector('[data-feedback=\"up\"]')?.getAttribute('aria-pressed') === 'true'",
            timeout=5000,
        )
        with page.expect_response(lambda r: "/api/feedback/" in r.url and r.request.method == "DELETE") as fb_del:
            up_btn.click()
        fb_del_ok = fb_del.value.status == 200
        page.wait_for_function(
            "() => document.querySelector('[data-feedback=\"up\"]')?.getAttribute('aria-pressed') === 'false'",
            timeout=5000,
        )
        with page.expect_response(lambda r: r.url.endswith("/api/feedback") and r.request.method == "PUT") as fb_down:
            down_btn.click()
        fb_down_ok = fb_down.value.status == 200
        page.locator(".feedback-panel").wait_for(state="visible", timeout=5000)
        feedback_comment = "Verify RLHF note"
        page.locator('.feedback-reason-chip[data-reason="incorrect"]').click()
        page.locator(".feedback-comment-input").fill(feedback_comment)
        shot_fb = ev_dir / "ui-feedback-panel.png"
        page.screenshot(path=str(shot_fb), full_page=False)
        screenshots["feedback_panel"] = str(shot_fb)
        with page.expect_response(lambda r: r.url.endswith("/api/feedback") and r.request.method == "PUT") as fb_submit:
            page.locator(".feedback-panel .btn-primary").click()
        fb_submit_ok = fb_submit.value.status == 200
        page.locator(".feedback-panel").wait_for(state="detached", timeout=5000)
        feedback_ui_ok = fb_up_ok and fb_del_ok and fb_down_ok and fb_submit_ok

        page.locator("#open-settings-btn").click()
        page.locator("#settings-modal").wait_for(state="visible", timeout=5000)
        settings_text = page.locator("#settings-modal").inner_text().lower()
        body_text = page.locator("body").inner_text().lower()
        no_engine_ui = all(
            tok not in body_text and tok not in settings_text
            for tok in ("llama.cpp", "llama-server", "vllm", "admin token")
        )
        shot_modal = ev_dir / "ui-settings-modal.png"
        page.screenshot(path=str(shot_modal), full_page=False)
        screenshots["settings_modal"] = str(shot_modal)
        before_save = page.evaluate("JSON.parse(localStorage.getItem('vimind_chat_state_v1'))")
        page.locator("#save-settings-btn").click()

        # Verify localStorage stores only { settings, selectedModel } and reload resets to #welcome-view
        raw_state = page.evaluate("localStorage.getItem('vimind_chat_state_v1')")
        parsed_state = json.loads(raw_state) if raw_state else {}
        settings_obj = parsed_state.get("settings") if isinstance(parsed_state.get("settings"), dict) else {}
        storage_minimal_ok = (
            before_save == {"settings": {"theme": "light"}}
            and bool(raw_state)
            and set(parsed_state.keys()) == {"settings", "selectedModel"}
            and settings_obj.get("lang") == "en"
            and "serverUrl" not in settings_obj
            and "apiKey" not in settings_obj
        )

        page.reload(wait_until="networkidle", timeout=15000)
        page.locator("#welcome-view:not(.hidden)").wait_for(state="visible", timeout=5000)
        reloaded_ephemeral_ok = page.locator("#messages-view.hidden").count() == 1

        # Verify Vietnamese remains selectable in Settings
        page.locator("#open-settings-btn").click()
        page.locator("#setting-lang").select_option("vi")
        page.locator("#save-settings-btn").click()
        vi_welcome_text = page.locator(".hero-title").inner_text().strip()
        vi_selectable_ok = vi_welcome_text == "Bạn muốn hỏi gì hôm nay?"

        # Verify /admin console unlock, SQLite traffic persistence, and Cloudflare status
        page.goto(f"{base_url}/admin", wait_until="networkidle", timeout=15000)
        page.locator("#nav-admin-btn").click()
        page.locator("#admin-auth-card").wait_for(state="visible", timeout=5000)
        page.locator("#admin-token-input").fill(VERIFY_ADMIN_TOKEN)
        page.locator("#admin-unlock-btn").click()
        page.locator("#admin-dashboard:not(.hidden)").wait_for(state="visible", timeout=10000)
        page.wait_for_function(
            """() => {
                const badge = document.getElementById('admin-db-backend-badge');
                return badge && badge.textContent.trim() === 'SQLITE';
            }""",
            timeout=10000,
        )
        for card in ("admin-inference-card", "admin-traffic-card", "admin-feedback-card"):
            page.locator(f"details#{card}:not([open]) > summary").click(timeout=5000)
        admin_mode_val = page.locator("#admin-inf-mode").input_value()
        admin_db_badge = page.locator("#admin-db-backend-badge").inner_text().strip()
        admin_cf_badge = page.locator("#admin-cf-badge").inner_text().strip()
        recent_turns_text = page.locator("#admin-recent-turns-body").inner_text()
        admin_token_in_session = page.evaluate("sessionStorage.getItem('vimind_admin_token')") == VERIFY_ADMIN_TOKEN
        admin_token_not_in_local = VERIFY_ADMIN_TOKEN not in (page.evaluate("JSON.stringify(localStorage)") or "")
        admin_console_ok = (
            admin_mode_val == "mock"
            and admin_db_badge == "SQLITE"
            and admin_cf_badge.upper() == "NOT CONFIGURED"
            and "Solve 3x + 7 = 22 step by step." in recent_turns_text
            and "👎 -1" in recent_turns_text
            and admin_token_in_session
            and admin_token_not_in_local
        )
        page.wait_for_function(
            "() => document.querySelector('#fb-total')?.textContent !== '—'",
            timeout=10000,
        )
        fb_total_text = page.locator("#fb-total").inner_text().strip()
        fb_neg_text = page.locator("#fb-negative").inner_text().strip()
        fb_reasons_text = page.locator("#admin-feedback-reasons").inner_text().lower()
        fb_body_initial = page.locator("#admin-feedback-body").inner_text()
        page.locator("#admin-feedback-rating").select_option("positive")
        page.wait_for_function(
            "() => !document.querySelector('#admin-feedback-body')?.innerText.includes('Verify RLHF note')",
            timeout=5000,
        )
        page.locator("#admin-feedback-rating").select_option("negative")
        page.wait_for_function(
            "() => document.querySelector('#admin-feedback-body')?.innerText.includes('Verify RLHF note')",
            timeout=5000,
        )
        with page.expect_download(timeout=10000) as dl_info:
            page.locator("#admin-feedback-export-btn").click()
        dl = dl_info.value
        dl_path = ev_dir / dl.suggested_filename
        dl.save_as(str(dl_path))
        dl_rows = [json.loads(line) for line in dl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        admin_feedback_ok = (
            int(fb_total_text.replace(",", "")) >= 1
            and int(fb_neg_text.replace(",", "")) >= 1
            and "incorrect" in fb_reasons_text
            and feedback_comment in fb_body_initial
            and dl.suggested_filename == "vimind-rlhf-feedback.jsonl"
            and any(
                row.get("rating") == -1
                and row.get("reason") == "incorrect"
                and row.get("comment") == feedback_comment
                for row in dl_rows
            )
        )
        page.locator("#admin-feedback-card").scroll_into_view_if_needed()
        shot_admin_fb = ev_dir / "ui-admin-feedback.png"
        page.screenshot(path=str(shot_admin_fb), full_page=False)
        screenshots["admin_feedback"] = str(shot_admin_fb)
        page.locator("#admin-inf-start-btn").scroll_into_view_if_needed()
        start_button = page.locator("#admin-inf-start-btn")
        start_requests = []

        def intercept_start(route):
            request = route.request
            start_requests.append({
                "method": request.method,
                "authenticated": request.headers.get("authorization") == f"Bearer {VERIFY_ADMIN_TOKEN}",
                "disabled": start_button.is_disabled(),
            })
            route.fulfill(status=202, json={"status": "starting"})

        page.route("**/api/admin/inference/start", intercept_start)
        start_button.click()
        page.locator("#admin-inf-result").filter(has_text="Colab is starting").wait_for(timeout=5000)
        start_ok = start_requests == [{"method": "POST", "authenticated": True, "disabled": True}]
        start_ok &= start_button.is_enabled()
        shot_admin = ev_dir / "ui-admin-console.png"
        page.screenshot(path=str(shot_admin), full_page=False)
        screenshots["admin_console"] = str(shot_admin)

        page.locator("#author-editor > summary").click()
        profile = context.request.get(base_url + "/api/author").json()
        unauthorized = httpx.put(base_url + "/api/admin/author", json=profile)
        author = context.new_page()
        author.goto(base_url)
        author.locator('a[href="/about"]').click()
        author.locator("#links").wait_for(timeout=5000)
        author.locator("#theme-toggle-btn").click()
        page.wait_for_selector('html[data-theme="dark"]', timeout=5000)
        author.locator("#theme-toggle-btn").click()
        page.wait_for_selector('html[data-theme="light"]', timeout=5000)
        editor = page.locator("#author-form")
        try:
            editor.locator('[name="title"]').fill("ViMind demo")
            editor.locator('[data-add="achievements"]').click()
            row = editor.locator("#achievements fieldset").last
            row.locator("input").fill("Demo milestone")
            row.locator("textarea").fill("Published results")
            editor.locator('[type="submit"]').click()
            editor.locator("output").filter(has_text="Đã lưu").wait_for(timeout=5000)
            author.reload()
            author.locator("#title").filter(has_text="ViMind demo").wait_for(timeout=5000)
            author.locator(".results strong").filter(has_text="Demo milestone").wait_for(timeout=5000)
            author.locator("#motion").click()
            author_ok = (unauthorized.status_code == 401 and author.locator("#surface").is_visible()
                         and author.locator("#motion").get_attribute("aria-label") == "Play animation")
            screenshots["author"] = str(ev_dir / "ui-author.png")
            author.screenshot(path=screenshots["author"], full_page=True)
        finally:
            httpx.put(base_url + "/api/admin/author", json=profile,
                      headers={"Authorization": f"Bearer {VERIFY_ADMIN_TOKEN}"}).raise_for_status()
        browser.close()

    passed = (
        initial_lang == "en"
        and welcome_text == "What would you like to ask today?"
        and removed_absent
        and initial_theme == "light"
        and toggled_theme == "dark"
        and restored_theme == "light"
        and english_stream_ok
        and no_engine_ui
        and storage_minimal_ok
        and reloaded_ephemeral_ok
        and vi_selectable_ok
        and counter_ok
        and token_cap_ok
        and feedback_ui_ok
        and admin_feedback_ok
        and start_ok
        and author_ok
        and admin_console_ok
        and len(console_errors) == 0
        and len(page_errors) == 0
    )
    record = {
        "feature": "browser-ui",
        "ok": passed,
        "initial_lang": initial_lang,
        "welcome_text": welcome_text,
        "removed_controls_absent": removed_absent,
        "themes": {"initial": initial_theme, "toggled": toggled_theme, "restored": restored_theme},
        "english_stream_ok": english_stream_ok,
        "no_engine_ui": no_engine_ui,
        "theme_only_ok": before_save == {"settings": {"theme": "light"}},
        "storage_minimal_ok": storage_minimal_ok,
        "reloaded_ephemeral_ok": reloaded_ephemeral_ok,
        "vi_selectable_ok": vi_selectable_ok,
        "author_ok": author_ok,
        "admin_console_ok": admin_console_ok,
        "counter_ok": counter_ok,
        "token_cap_ok": token_cap_ok,
        "feedback_ui_ok": feedback_ui_ok,
        "admin_feedback_ok": admin_feedback_ok,
        "mocked_start_requests": start_requests,
        "start_ok": start_ok,
        "admin_db_badge": admin_db_badge,
        "admin_cf_badge": admin_cf_badge,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "screenshots": screenshots,
    }
    _write_json(ev_dir / "browser-ui.json", record)
    return record


FEATURES = {
    "health-and-models": _drive_health_and_models,
    "mock-chat-sse": _drive_mock_chat_sse,
    "rlhf-feedback": _drive_rlhf_feedback,
    "admin-inference": _drive_admin_inference,
    "static-assets": _drive_static_assets,
    "browser-ui": _drive_browser_ui,
}


def cmd_drive(args: argparse.Namespace) -> int:
    state = _load_state(args.run_id)
    base_url = state["base_url"]
    ev_dir = _evidence_dir(args.run_id, args.evidence_dir)
    ev_dir.mkdir(parents=True, exist_ok=True)

    selected = list(FEATURES.keys()) if args.feature == "all" else [args.feature]
    if not (_state_dir(args.run_id) / "web" / "server.py").is_file():
        raise SystemExit("Relaunch with this harness before driving the admin start endpoint.")
    outcomes = []
    for name in selected:
        kwargs = {"web": _state_dir(args.run_id) / "web"} if name == "admin-inference" else {}
        outcomes.append(FEATURES[name](base_url, ev_dir, **kwargs))
    all_ok = all(item["ok"] for item in outcomes)

    summary = {
        "ok": all_ok,
        "run_id": args.run_id,
        "base_url": base_url,
        "evidence_dir": str(ev_dir),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "features": {item["feature"]: item["ok"] for item in outcomes},
    }
    _write_json(ev_dir / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if all_ok else 1


def cmd_cleanup(args: argparse.Namespace) -> int:
    sdir = _state_dir(args.run_id)
    sfile = _state_file(args.run_id)
    stopped_pid = None
    if sfile.exists():
        state = json.loads(sfile.read_text(encoding="utf-8"))
        pid = int(state["pid"])
        stopped_pid = pid
        if _pid_alive(pid):
            try:
                os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and _pid_alive(pid):
                time.sleep(0.1)
            if _pid_alive(pid):
                try:
                    os.killpg(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    if sdir.exists():
        for child in sorted(sdir.rglob("*"), reverse=True):
            if child.is_file() or child.is_symlink():
                child.unlink()
            elif child.is_dir():
                child.rmdir()
        sdir.rmdir()

    print(
        json.dumps(
            {
                "ok": True,
                "run_id": args.run_id,
                "stopped_pid": stopped_pid,
                "removed_state_dir": str(sdir),
                "evidence_preserved_under": str(DEFAULT_EVIDENCE_ROOT / args.run_id),
            },
            ensure_ascii=False,
        )
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ViMind verification harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_launch = sub.add_parser("launch")
    p_launch.add_argument("--run-id", required=True)
    p_launch.add_argument("--port", type=int, default=18080)
    p_launch.add_argument("--timeout", type=float, default=15.0)
    p_launch.set_defaults(func=cmd_launch)

    p_doc = sub.add_parser("doctor")
    p_doc.add_argument("--run-id", required=True)
    p_doc.set_defaults(func=cmd_doctor)

    p_drive = sub.add_parser("drive")
    p_drive.add_argument("--run-id", required=True)
    p_drive.add_argument("--feature", choices=["all", *FEATURES.keys()], default="all")
    p_drive.add_argument("--evidence-dir", default=None)
    p_drive.set_defaults(func=cmd_drive)

    p_clean = sub.add_parser("cleanup")
    p_clean.add_argument("--run-id", required=True)
    p_clean.set_defaults(func=cmd_cleanup)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
