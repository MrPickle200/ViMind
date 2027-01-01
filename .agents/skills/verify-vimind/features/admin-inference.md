# Admin inference configuration

Admin inference configuration, traffic reporting, and RLHF feedback endpoints let an authenticated admin inspect, test, start Colab, and update the server-owned `llama.cpp` (`llama-server`) endpoint URL and API key at runtime and view storage/Cloudflare traffic and RLHF ratings while blocking unauthenticated callers, removed public settings routes, and SSRF targets.

## Sub-features

- `admin-auth-required` returns HTTP `401` without a Bearer token, HTTP `403` with a wrong token, and HTTP `503` when `VIMIND_ADMIN_TOKEN` is unset (unless `VIMIND_ALLOW_LOCAL_ADMIN=1`) across `GET /api/admin/inference`, `PUT /api/admin/inference`, `POST /api/admin/inference/test`, `POST /api/admin/inference/start`, `GET /api/admin/traffic`, `GET /api/admin/feedback`, and `GET /api/admin/feedback/export`.
- `admin-start` sends a server-authenticated request to `/start?rotate=true`. On `502`/`503`/`504` it sleeps 2 seconds, checks `GET /status`, and retries `/start?rotate=true` if `status == "idle"`. On conflict (`409`) the gateway reads the existing session status. A start acknowledgement does not prove readiness.
- `removed-settings-endpoint` returns HTTP `404` or `405` for the removed `PUT /api/settings/inference` route.
- `admin-key-masked` returns `has_api_key` without echoing raw `api_key`, preserves an existing key when omitted (`null`), and clears it when passed as `""`.
- `admin-config-log` appends a masked `source=admin_ui` entry to `web/inference-config.log` on `PUT /api/admin/inference` (e.g., `****3456` for `verify-secret-123456`).
- `ssrf-validation-blocked` rejects `169.254.169.254`, `metadata.google.internal`, embedded URL credentials, and `http://`/loopback targets (when `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`) with HTTP `400` on configuration and probe routes. An empty URL fails a llama configuration update. A probe with an empty URL uses the current URL.
- `admin-traffic-api` returns `ok: true`, `storage` (`backend: "sqlite"` when `SUPABASE_*` are blank, `total_sessions`, `total_messages`, `turns_last_24h`, `by_backend`, `daily`, `recent_turns` where each turn includes `rating`: `1`, `-1`, or `null`), and `cloudflare` (`configured: false` when `CLOUDFLARE_*` are blank) from `GET /api/admin/traffic?days=7`.
- `admin-feedback-api` exposes `GET /api/admin/feedback?days=7&rating=all&limit=50` (stats across the window plus filtered previews) and `GET /api/admin/feedback/export?days=30&rating=all&limit=5000` (`application/x-ndjson`, `vimind-rlhf-feedback.jsonl`). See [RLHF user feedback](./rlhf-feedback.md) for full details.

## How to get to it (user POV)

- Open `/admin`, click `Admin Console`, enter `VIMIND_ADMIN_TOKEN`, and use the Inference Server, User Traffic, and RLHF Feedback cards.
- Click **Start Server** to request a rotating Colab session, then **Test Connection** to check availability. A real launch requires a configured manager and `VIMIND_MANAGER_TOKEN` on the API server.
- Call `GET /api/admin/inference`, `PUT /api/admin/inference`, `POST /api/admin/inference/test`, `POST /api/admin/inference/start`, `GET /api/admin/traffic?days=7`, `GET /api/admin/feedback?days=7&rating=all`, or `GET /api/admin/feedback/export?days=30` directly with `Authorization: Bearer <VIMIND_ADMIN_TOKEN>`.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080` (sets `VIMIND_ADMIN_TOKEN`, `VIMIND_ALLOW_LOCAL_ADMIN=0`, `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`, and blanks `SUPABASE_*`/`CLOUDFLARE_*`).
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run admin & traffic suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature admin-inference`. Exit code `0` and `admin-inference.json` confirm `401`/`403` auth checks across inference, traffic, and feedback routes, `removed_settings_inference_status` (`404`/`405`), `key_lifecycle_ok: true`, `admin_log_ok: true`, `traffic_ok: true` (`sqlite`, `cloudflare.configured: false`, `rating` field present on turns when non-empty), `feedback_admin_ok: true`, and `400` for empty `llama` URL and all SSRF probes.

- Check `start_status` for missing admin credentials (401), wrong credentials (403) and an authorized request without manager credentials (503). The harness deliberately blanks the manager token. To exercise the success and conflict paths with a mock manager, run `python -m unittest web.test_admin_start web.test_feedback` from the repository root.

## Gotchas

- `launch` sets `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `CLOUDFLARE_API_TOKEN`, and `CLOUDFLARE_ZONE_ID` to `""` (not `pop`) so `_load_dotenv()`'s `os.environ.setdefault` cannot inject live `.env` credentials during tests.
- In local development against a local `llama-server` on `http://127.0.0.1:8000/v1`, set `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=1`. Keep it `0` in production.
- `PUT /api/admin/inference` updates `ACTIVE_CONFIG` in memory (does not write `.env`) and appends a masked `source=admin_ui` line to the gitignored `web/inference-config.log`.
- `validate_inference_url` checks DNS at validation time only (no IP pinning in `probe_llama_server` or `AsyncOpenAI`).
