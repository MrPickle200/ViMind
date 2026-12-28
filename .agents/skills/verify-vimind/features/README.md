# ViMind verification map

This directory is the maintained source for verifying the user-facing behavior of ViMind Web Chat (`llama.cpp` unified backend). Read this index before driving the app, then open the matching feature file.

## Baseline preconditions

- Launch `web/server.py` on `http://127.0.0.1:18080` with `VIMIND_BACKEND=mock`, `VIMIND_ADMIN_TOKEN`, and `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0` using a unique `--run-id`.
- Run `verify_vimind.py doctor --run-id "$RUN_ID"` and confirm `ok: true`.
- Never drive an instance that was not started by this verification run.
- Use `/home/daoviet/venvs/vimind/bin/python3` (has `fastapi`, `uvicorn`, `httpx`, `openai`, `playwright`).

## Driving conventions

- Run all lifecycle and feature actions through `.agents/skills/verify-vimind/scripts/verify_vimind.py`.
- Keep one `--run-id` and one `--port` per concurrent run.
- Leave proof artifacts under `/tmp/vimind-verify-evidence/<run-id>/`; never delete them during cleanup.

## Proof and skip reporting

- Capture exact HTTP status codes, JSON bodies, headers, raw SSE frames including `[DONE]`, and Chromium screenshots for UI proof.
- Test both happy paths and negative paths (invalid sampling params, client `base_url`/`mode` spoofing, admin auth failures, SSRF blocks).

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing user-visible behavior, followed by exactly four H2 sections in this order:
1. `Sub-features`
2. `How to get to it (user POV)`
3. `Driving it with verify_vimind.py`
4. `Gotchas`

## Features

- [Health and models](./health-and-models.md) covers backend readiness, effective mode, `llama-server` launch command, zero secret leakage, and model catalog.
- [Mock chat SSE streaming](./mock-chat-sse.md) covers streaming chat responses, telemetry metadata, `[DONE]` termination, ignoring client `mode`/`base_url` overrides, and sampling validation.
- [Admin inference configuration](./admin-inference.md) covers admin token auth (`401`/`403`), key masking, and SSRF validation (`400`) on dynamic URLs.
- [Static SPA assets](./static-assets.md) covers serving `index.html`, `app.js`, `styles.css`, and app icon with key interactive DOM handles present.
- [Browser UI](./browser-ui.md) covers headless Chromium rendering, theme toggle, live SSE DOM streaming, `#inference-modal`, `localStorage` persistence, and screenshots.
