# Health and models

Health and models report whether the ViMind gateway is ready, avoid leaking connection secrets, allow `https://vimind.tech` via CORS, and return the clean user-facing model catalog.

## Sub-features

- `health-ready` returns HTTP `200` with `ok: true` and `app: "ViMind"`.
- `health-no-leak` omits `base_url`, `api_key`, and `launch_command` from `/api/health`.
- `health-cors` returns `Access-Control-Allow-Origin: https://vimind.tech` for allowed cross-origin requests.
- `models-catalog` returns at least 2 user-facing models including `vimind-176m`.

## How to get to it (user POV)

- Load `/` in a browser; the SPA fetches `GET /api/models` (via `window.VIMIND_API_BASE` when deployed cross-origin).
- Query `GET /api/health` or `GET /api/models` directly over HTTP.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run feature suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature health-and-models`. Exit code `0` and `health-and-models.json` confirm `ok: true`, `no_secret_leak: true`, and `cors_origin: "https://vimind.tech"`.

## Gotchas

- `launch` forces `VIMIND_BACKEND=mock`, so `health.mode` stays `"mock"` regardless of any local `llama-server` on port `8000`.
