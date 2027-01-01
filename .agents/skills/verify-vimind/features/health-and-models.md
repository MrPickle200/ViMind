# Health and models

Health and models report whether the ViMind gateway is ready, avoid leaking connection secrets, enforce the CORS origin allowlist (`VIMIND_CORS_ORIGINS`), and return the clean user-facing model catalog.

## Sub-features

- `health-ready` returns HTTP `200` with `ok: true`, `app: "ViMind"`, `version: "v1.0"`, `mode`, `inference_online`, and `model`.
- `health-no-leak` omits `base_url`, `api_key`, and `launch_command` from `/api/health`.
- `health-cors` returns `Access-Control-Allow-Origin: https://vimind.tech` for allowed origins, allows `DELETE` in `OPTIONS` preflight `Access-Control-Allow-Methods` (required for feedback removal), and omits `Access-Control-Allow-Origin` for untrusted origins (e.g., `https://evil.example`).
- `models-catalog` returns both `vimind-176m` and `vimind-176m-pretrain` (`GET` only; `POST /api/models` returns `405`).

## How to get to it (user POV)

- Load `/` or `/admin` in a browser; `app.js` calls `GET /api/models` (via `window.VIMIND_API_BASE` when deployed cross-origin, falling back to built-in defaults on error). The SPA does not call `/api/health`.
- Query `GET /api/health` or `GET /api/models` directly over HTTP.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run feature suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature health-and-models`. Exit code `0` and `health-and-models.json` confirm `ok: true`, `health_schema_ok: true`, `no_secret_leak: true`, `cors_origin: "https://vimind.tech"`, `cors_untrusted_blocked: true`, `cors_delete_preflight_ok: true`, and `models_post_405: true`.

## Gotchas

- `launch` forces `VIMIND_BACKEND=mock` and pins `VIMIND_CORS_ORIGINS=https://vimind.tech` and `VIMIND_INFERENCE_MODEL=vimind-176m` in the child process, so `health.mode` stays `"mock"` and `inference_online` stays `false` regardless of any local `llama-server` on port `8000`.
- In `llama` mode (`VIMIND_BACKEND=llama`), `/api/health` synchronously calls `probe_llama_server(..., timeout=2.5)` to compute `inference_online`.
- `get_inference_spec()` in `web/llama_client.py` (containing `launch_command`) is unused legacy code and is not exposed by `/api/health`.
