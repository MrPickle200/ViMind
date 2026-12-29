# Admin inference configuration

Admin inference configuration lets an authenticated admin inspect, test, and update the server-owned `llama.cpp` (`llama-server`) endpoint URL and API key at runtime over HTTP while blocking unauthenticated callers and SSRF targets.

## Sub-features

- `admin-auth-required` returns HTTP `401` without a Bearer token, HTTP `403` with a wrong token, and HTTP `503` when `VIMIND_ADMIN_TOKEN` is unset (unless `VIMIND_ALLOW_LOCAL_ADMIN=1`) across `GET /api/admin/inference`, `PUT /api/admin/inference`, and `POST /api/admin/inference/test`.
- `admin-key-masked` returns `has_api_key` without echoing raw `api_key`, preserves an existing key when omitted (`null`), and clears it when passed as `""`.
- `ssrf-validation-blocked` rejects `169.254.169.254`, `metadata.google.internal`, embedded URL credentials, empty `base_url` with `mode: "llama"`, and `http://`/loopback targets (when `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`) with HTTP `400` on both `PUT /api/admin/inference` and `POST /api/admin/inference/test`.
- `settings-inference-endpoint` gates `PUT /api/settings/inference` behind `_require_admin` unless `VIMIND_ALLOW_UI_CONFIG=1`, validates `server_url` with SSRF checks, and appends a masked entry (`source=settings_ui`) to `web/inference-config.log`.

## How to get to it (user POV)

- Call `GET /api/admin/inference`, `PUT /api/admin/inference`, or `POST /api/admin/inference/test` with `Authorization: Bearer <VIMIND_ADMIN_TOKEN>`. (The SPA no longer exposes an admin token input or test-URL button.)
- From the SPA `#settings-modal`, saving a non-empty `Inference Server URL` or `Inference Server API Key` sends `PUT /api/settings/inference` without an `Authorization` header (succeeds without admin auth only when `VIMIND_ALLOW_UI_CONFIG=1`).

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080` (sets `VIMIND_ADMIN_TOKEN`, `VIMIND_ALLOW_LOCAL_ADMIN=0`, `VIMIND_ALLOW_UI_CONFIG=0`, and `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`).
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run admin & SSRF suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature admin-inference`. Exit code `0` and `admin-inference.json` confirm `401`/`403` auth checks, `key_lifecycle_ok: true` (mask, preserve, clear), `settings_unauth_status: 401`, and `400` for `empty_llama_status`, `ssrf_metadata_status`, `ssrf_loopback_status`, `ssrf_probe_status`, `ssrf_creds_status`, and `ssrf_gce_status`.

## Gotchas

- In local development against a local `llama-server` on `http://127.0.0.1:8000/v1`, set `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=1` (and `VIMIND_ALLOW_UI_CONFIG=1` if saving from `#settings-modal`). Keep both `0` in production.
- `/api/admin/*` updates are in-memory only and do not write `.env` or `web/inference-config.log`; only `PUT /api/settings/inference` and `POST /api/chat/completions` (with non-empty `server_url`) append masked log entries.
- `.env` is loaded once at server startup via `os.environ.setdefault` (never overrides process env).
- `validate_inference_url` checks DNS at validation time only (no IP pinning in `probe_llama_server` or `AsyncOpenAI`).
