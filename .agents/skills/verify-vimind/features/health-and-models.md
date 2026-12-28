# Health and models

Health and models report whether the ViMind gateway is ready, which backend mode is active (`mock` or `llama`), the `llama-server` launch command, and the selectable model list without leaking the configured URL or API key.

## Sub-features

- `health-ready` returns HTTP `200` with `ok: true`, `app: "ViMind"`, and `launch_command` referencing `llama-server`.
- `health-no-leak` omits `base_url` and `api_key` from `/api/health` and `inference_defaults`.
- `models-catalog` returns at least 3 models including `vimind-176m`, `vimind-176m-pretrain`, and `vimind-llama-server`.

## How to get to it (user POV)

- Load `/` in a browser; the SPA calls `GET /api/health` and `GET /api/models` on startup to populate the status pill and model dropdown.
- Query `GET /api/health` or `GET /api/models` directly over HTTP.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run feature suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature health-and-models`. Exit code `0` and `health-and-models.json` show `"ok": true` and `"no_secret_leak": true`.

## Gotchas

- `launch` forces `VIMIND_BACKEND=mock`, so `health.mode` stays `"mock"` regardless of any local `llama-server` on port `8000`.
