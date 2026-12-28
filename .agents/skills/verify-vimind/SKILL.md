---
name: verify-vimind
description: "Drive and verify the ViMind FastAPI web chat gateway and static SPA (health, models, SSE mock streaming, sampling validation, vLLM probe fallback, static assets). Use when changing web/server.py, web/vllm_client.py, or web/static/* and proving behavior on the running app."
---

# Verify ViMind

This skill drives the real `web/server.py` FastAPI server on an isolated loopback port and captures durable HTTP/SSE proof artifacts. Read `features/README.md` before driving a feature.

> **Browser ready:** Playwright (`1.66.1`) and headless Chromium (`v1260`) are installed in `/home/daoviet/venvs/vimind` and verified working. Use `--feature browser-ui` (or `--feature all`) for live DOM interaction, theme toggle, SSE rendering, `localStorage` persistence, and screenshots.

## Helpers

The executable helper lives at `.agents/skills/verify-vimind/scripts/verify_vimind.py` (requires `/home/daoviet/venvs/vimind/bin/python3` or any Python 3.12+ env with `fastapi`, `uvicorn`, and `httpx` installed).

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

Launch waits until `GET /api/health` returns HTTP `200` with `ok: true` and `app: "ViMind"` (usable, not just TCP-listening). Runtime state (PID, port, log path, launch timestamp) is written to `/tmp/vimind-verify-<run-id>/state.json`, and server logs go to `/tmp/vimind-verify-<run-id>/server.log`.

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

Run all mapped HTTP/SSE features or a single feature:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive \
  --run-id "$RUN_ID" \
  --feature mock-chat-sse
```

Valid `--feature` values:
- `health-and-models`: `GET /api/health` and `GET /api/models` schema, `llama-server` command, and no leakage of `base_url` or `api_key`.
- `mock-chat-sse`: `POST /api/chat/completions` streaming SSE `delta` chunks, final `meta` event, and terminal `[DONE]` marker; ignores client-supplied `mode`/`base_url` spoofing and rejects `temperature: 9.9` with HTTP `422`.
- `admin-inference`: verifies `/api/admin/inference` returns `401` without token, `403` on wrong token, masks `api_key` (`has_api_key`), and rejects SSRF URLs (`169.254.169.254`, loopback in production mode) with HTTP `400`.
- `static-assets`: `GET /`, `/static/app.js`, `/static/styles.css`, `/assets/icon.png` return HTTP `200` with expected content types and `llama.cpp` / admin DOM handles.
- `browser-ui`: launches headless Chromium via Playwright, verifies `#welcome-view`, Light/Dark theme toggle, real SSE mock streaming until `.typing-cursor` disappears, `#inference-modal` (`llama-server`), `localStorage` persistence across reload, zero console/page errors, and captures 4 PNG screenshots.
- `all`: runs all five suites above and writes a combined `summary.json`.

You can also inspect any endpoint directly with `curl` against `http://127.0.0.1:18080`:

```bash
curl -sS http://127.0.0.1:18080/api/health
curl -N -sS -X POST http://127.0.0.1:18080/api/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Giải phương trình 3x + 7 = 22"}],"mode":"mock","model":"vimind-176m"}'
```

## Evidence

Every `drive` run writes durable artifacts under `/tmp/vimind-verify-evidence/<run-id>/` (outside the scratch dir deleted by cleanup):
- `summary.json`: pass/fail per sub-feature with HTTP status codes and timestamps.
- `<feature>.json` or `<feature>.sse.txt`: exact request payloads, response headers, status codes, raw SSE frames, and parsed assertions.

Proof standards:
- Exercise the real HTTP/SSE server path, not direct Python imports of `build_mock_reply`.
- Record the full SSE sequence (at least one `delta`, one `meta`, and literal `[DONE]`), not only HTTP `200`.
- Verify negative paths (invalid sampling parameters return HTTP `422`; unreachable vLLM returns `reachable: false` and SSE `error` + `[DONE]`).
- For UI-only changes (theme, layout, markdown rendering, `localStorage` persistence), explicitly report browser verification as unverified unless run in a real browser / Playwright.

## Cleanup

Always tear down the instance you started, even after a failed drive:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py cleanup \
  --run-id "$RUN_ID"
```

Cleanup sends `SIGTERM` (then `SIGKILL` after 5s if needed) **only** to the exact PID recorded in `/tmp/vimind-verify-<run-id>/state.json` and removes `/tmp/vimind-verify-<run-id>/`. It never kills by process name and never removes `/tmp/vimind-verify-evidence/<run-id>/`.

## Maintenance

When routes, static assets, or user flows change, run `/maintain-verification-skill` to bring this file and `features/` back in line with the app.
