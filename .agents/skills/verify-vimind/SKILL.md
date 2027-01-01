---
name: verify-vimind
description: "Drive and verify the ViMind FastAPI web chat gateway and static SPA (health, models, bilingual SSE mock streaming, sampling validation, admin Start Server, inference & traffic API, SSRF guards, static assets, Playwright browser UI including /admin). Use when changing web/server.py, web/store.py, web/traffic.py, web/llama_client.py, web/build_pages.sh, or web/static/* and proving behavior on the running app."
---

# Verify ViMind

This skill drives the real `web/server.py` FastAPI server on an isolated loopback port and captures durable HTTP/SSE proof artifacts. Read `features/README.md` before driving a feature.

> **Browser ready:** Playwright and headless Chromium are installed in `/home/daoviet/venvs/vimind`. Use `--feature browser-ui` (or `--feature all`) for live DOM interaction, English default + Vietnamese toggle, theme toggle, SSE rendering, ephemeral reload behavior, `/admin` console unlock + SQLite traffic view, and screenshots.

## Helpers

The executable helper lives at `.agents/skills/verify-vimind/scripts/verify_vimind.py` (requires `/home/daoviet/venvs/vimind/bin/python3` or any Python 3.12+ env with `fastapi`, `uvicorn`, `httpx`, `openai`, and `playwright` installed).

```bash
export PYTHON=/home/daoviet/venvs/vimind/bin/python3
export VERIFY=.agents/skills/verify-vimind/scripts/verify_vimind.py
export RUN_ID=run-$(date +%s)
```

Subcommands:
- `$PYTHON $VERIFY launch --run-id "$RUN_ID" --port 18080`
- `$PYTHON $VERIFY doctor --run-id "$RUN_ID"`
- `$PYTHON $VERIFY drive --run-id "$RUN_ID" --feature all`
- `$PYTHON $VERIFY cleanup --run-id "$RUN_ID"`

Use `--evidence-dir <path>` on `drive` to override the default durable evidence path (`/tmp/vimind-verify-evidence/<run-id>/`).

## Launch

Start an isolated instance of `web/server.py` bound to `127.0.0.1` on a dedicated port (default `18080`, separate from the user's `8080`). Do not reuse an already-running server.

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py launch \
  --run-id "$RUN_ID" \
  --port 18080
```

Launch pins `VIMIND_AUTHOR_PATH` inside the temporary web directory. Launch snapshots the Python modules, static files and assets from `web/` under `/tmp/vimind-verify-<run-id>/web/`. Relaunch after changing those sources. The snapshot excludes the project `.env`, database, and inference log. Launch pins the allowed origin to `https://vimind.tech` and model to `vimind-176m`. It blanks `VIMIND_MANAGER_TOKEN`, `VIMIND_INFERENCE_API_KEY` and `VIMIND_INFERENCE_URL` even if exported.

Launch sets `VIMIND_BACKEND=mock`, `VIMIND_ADMIN_TOKEN`, `VIMIND_ALLOW_LOCAL_ADMIN=0`, `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`, and sets `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `CLOUDFLARE_API_TOKEN`, and `CLOUDFLARE_ZONE_ID` to `""` so `_load_dotenv()` (`os.environ.setdefault`) cannot pull live credentials from `.env`. Test runs therefore persist to local SQLite (`web/data/chat.db`) instead of production Supabase, and report Cloudflare Analytics as `configured: false`.

Launch waits until `GET /api/health` returns HTTP `200` with `ok: true` and `app: "ViMind"`. Runtime state (PID, port, log path, launch timestamp) is written to `/tmp/vimind-verify-<run-id>/state.json`, and server logs go to `/tmp/vimind-verify-<run-id>/server.log`.

To isolate multiple runs, give each run a distinct `--run-id` and `--port`.

## Doctor

Run this read-only check before driving features or whenever something looks off:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py doctor \
  --run-id "$RUN_ID"
```

Doctor verifies:
1. The recorded PID from `/tmp/vimind-verify-<run-id>/state.json` is still alive.
2. `GET /api/health` returns HTTP `200`, `ok: true`, `app: "ViMind"`.
3. `GET /api/models` returns HTTP `200` with a non-empty `models` list.
4. `GET /` returns HTTP `200` HTML containing `ViMind`.

Exit code `0` means the instance is worth driving. Non-zero prints the exact failed check and stops without touching state.

## Drive

Use Bash and a `python3` on PATH for the temporary Pages build. Run all mapped HTTP/SSE/browser features or a single feature:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive \
  --run-id "$RUN_ID" \
  --feature mock-chat-sse
```

Valid `--feature` values:
- `health-and-models`: `GET /api/health` full schema (`ok`, `app`, `version`, `mode`, `inference_online`, `model`), no leakage of `base_url`/`api_key`/`launch_command`, CORS allowed (`https://vimind.tech`), `OPTIONS` preflight allows `DELETE`, untrusted origin blocked, `GET /api/models` catalog, and `POST /api/models` → `405`.
- `mock-chat-sse`: `POST /api/chat/completions` streaming SSE `delta` chunks, `session_id` and `message_id` echoed in `meta` (`backend: "mock"`), and terminal `[DONE]`; verifies English reply for English prompt and Vietnamese reply for Vietnamese prompt; ignores spoofed `mode`/`base_url`/`server_url`/`api_key`; checks the 40-message, 4,000-character and 2,048-token API limits and rejects out-of-range sampling parameters (`temperature`, `top_p`, `top_k`, `repetition_penalty`, `max_tokens`) with HTTP `422`.
- `rlhf-feedback`: exercises `PUT /api/feedback` create (`+1`) and idempotent update (`-1` with `reason`, `comment`, spoofed `model`/`backend` ignored), `404` unknown/mismatched session, `422` validation errors, Bearer-protected `GET /api/admin/feedback` stats/filter/pairing, Bearer-protected `GET /api/admin/feedback/export` (`application/x-ndjson`), `recent_turns[].rating` in `/api/admin/traffic`, and `DELETE /api/feedback/{message_id}?session_id=...` (mismatch `404`, match `200`, repeat `404`). Saves `rlhf-feedback.jsonl` and cleans up its synthetic feedback row.
- `admin-inference`: verifies Bearer auth (`401`/`403`) across `GET/PUT /api/admin/inference`, `POST /api/admin/inference/test`, `POST /api/admin/inference/start`, `GET /api/admin/traffic?days=7`, `GET /api/admin/feedback`, and `GET /api/admin/feedback/export`; checks HTTP `503` on authenticated start without a manager token. It asserts removed `PUT /api/settings/inference` returns `404`/`405`; verifies non-empty `api_key` masking/preservation/clearing (`has_api_key`) and masked `source=admin_ui` entry in `web/inference-config.log`; verifies `traffic` returns `storage.backend: "sqlite"`, turn `rating` keys, and `cloudflare.configured: false`; verifies empty `llama` URL and SSRF rejections (`400`).
- `static-assets`: `GET /about`, theme and author scripts and styles, demo GIF, `GET /`, `/admin`, `/admin/`, `/static/app.js`, `/static/admin.js`, `/static/styles.css`, `/assets/icon.png` return HTTP `200` with expected content types and markers (including `<html lang="en" data-theme="light">`, English welcome copy, `session_id`, and RLHF feedback markers on `/admin`, `app.js`, and `admin.js`), zero leaked engine/admin/removed-control markers on `/` (`attach-btn`, `file-input`, `attachment-badge`, `mic-btn`, `chat-history-list`, `setting-server-url`, `setting-server-api-key`, `admin-panel`, `admin-token-input`), zero references to `/api/settings/inference` in `app.js`, and `404` on missing static/asset paths. Builds a temporary Pages bundle to verify API injection order, hashed URLs and no-cache headers.
- `browser-ui`: launches headless Chromium via Playwright, verifies `<html lang="en" data-theme="light">`, English `#welcome-view`, absence of removed controls, Light/Dark theme toggle, composer counter and 768-token slider cap, real SSE English mock streaming until `.typing-cursor` disappears, thumbs-up/down RLHF feedback UI (toggle on/off + inline reason/comment panel), `#settings-modal` with zero engine/admin text, minimal `localStorage.vimind_chat_state_v1` (`{ settings, selectedModel }` only), ephemeral reload back to `#welcome-view`, Vietnamese language switching in Settings, `/admin` console unlock (`sessionStorage` only) showing `SQLITE` backend, the streamed prompt and `👎 -1` rating badge in `#admin-recent-turns-body`, `#admin-feedback-card` filter and **Export JSONL** download, zero console/page errors, and captures 8 PNG screenshots including the public profile.
  - The Start Server click uses a Playwright stub for HTTP `202`. Verify one authenticated POST, pending button disablement, feedback and re-enablement. No Colab session starts. The separate API suite exercises the real route without manager credentials.
- `browser-ui` also checks the animated welcome SVG, a stubbed zero-star GitHub response, initially collapsed dashboard sections, authenticated profile edits, public rendering, cross-tab theme sync and the graph pause control. A fresh theme toggle writes only `settings.theme` until Settings is saved.
- `all`: runs all six suites above and writes a combined `summary.json`.

You can also inspect any endpoint directly with `curl` against `http://127.0.0.1:18080`:

```bash
curl -sS http://127.0.0.1:18080/api/health
curl -N -sS -X POST http://127.0.0.1:18080/api/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Solve 3x + 7 = 22 step by step."}],"model":"vimind-176m","session_id":"demo-1"}'
```

## Evidence

Every `drive` run writes durable artifacts under `/tmp/vimind-verify-evidence/<run-id>/` (outside the scratch dir deleted by cleanup):
- `summary.json`: pass/fail per selected feature and run timestamp. Use a new `--evidence-dir` to preserve earlier drives when repeating a suite.
- `<feature>.json`, `rlhf-feedback.jsonl`, and `mock-chat-sse.{sse,vi,boundary}.txt`: exact status codes, parsed assertions, raw SSE frames, exported JSONL sample, and screenshot paths.

Proof standards:
- Exercise the real HTTP/SSE server path, not direct Python imports of `build_mock_reply`.
- Record the full SSE sequence (at least one `delta`, one `meta` with `session_id`, and literal `[DONE]`), not only HTTP `200`.
- Verify negative paths (invalid sampling parameters return HTTP `422`; unauthenticated/wrong-token `/api/admin/*` return `401`/`403`; removed `PUT /api/settings/inference` returns `404`/`405`; SSRF admin URLs return `400`).
- Cleanup removes the snapshot database and masked inference log with the run directory. Keep evidence outside that directory.

## Cleanup

Always tear down the instance you started, even after a failed drive:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py cleanup \
  --run-id "$RUN_ID"
```

Cleanup sends `SIGTERM` (then `SIGKILL` after 5s if needed) **only** to the process group led by the PID recorded in `/tmp/vimind-verify-<run-id>/state.json` and removes `/tmp/vimind-verify-<run-id>/`. It never kills by process name and never removes `/tmp/vimind-verify-evidence/<run-id>/`.

## Maintenance

When routes, static assets, or user flows change, update this file, `features/`, and `scripts/verify_vimind.py` together to match the live app contract.
