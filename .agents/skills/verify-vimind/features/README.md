# ViMind verification map

This directory is the maintained source for verifying the user-facing behavior of ViMind Web Chat (`llama.cpp` unified backend, English default UI, ephemeral client state with server-side chat persistence, and `/admin` console). Read this index before driving the app, then open the matching feature file.

## Baseline preconditions

- Launch `web/server.py` on `http://127.0.0.1:18080` with `VIMIND_BACKEND=mock`, `VIMIND_ADMIN_TOKEN`, `VIMIND_ALLOW_LOCAL_ADMIN=0`, `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`, a blank manager token, and `SUPABASE_*`/`CLOUDFLARE_*` set to `""` (via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`).
- Run `verify_vimind.py doctor --run-id "$RUN_ID"` and confirm `ok: true`.
- Never drive an instance that was not started by this verification run.
- Use `/home/daoviet/venvs/vimind/bin/python3` (has `fastapi`, `uvicorn`, `httpx`, `openai`, `playwright`).

## Driving conventions

- Run all lifecycle and feature actions through `.agents/skills/verify-vimind/scripts/verify_vimind.py`.
- Keep one `--run-id` and one `--port` per concurrent run.
- Leave proof artifacts under `/tmp/vimind-verify-evidence/<run-id>/`; never delete them during cleanup.
- Launch copies the application into the run directory. Its SQLite database and config log disappear at cleanup. Relaunch after source changes.

## Proof and skip reporting

- Capture exact HTTP status codes, JSON bodies, raw SSE frames including `[DONE]`, and Chromium screenshots for UI proof.
- Test both happy paths and negative paths (invalid sampling params, ignored client overrides, admin auth failures, Start Server authorization and missing manager credentials, removed `PUT /api/settings/inference`, SSRF blocks, removed DOM controls).

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing user-visible behavior, followed by exactly four H2 sections in this order:
1. `Sub-features`
2. `How to get to it (user POV)`
3. `Driving it with verify_vimind.py`
4. `Gotchas`

## Features

- [Health and models](./health-and-models.md) covers backend readiness, effective mode, CORS allowlist/blocking, zero secret leakage, and model catalog.
- [Mock chat SSE streaming](./mock-chat-sse.md) covers bilingual SSE streaming, `session_id` and `message_id` echo & persistence, `[DONE]` termination, ignored client overrides, message validation and sampling bounds.
- [RLHF user feedback](./rlhf-feedback.md) covers `PUT`/`DELETE /api/feedback`, admin feedback summary and JSONL export, spoof/ownership/validation checks, and `recent_turns[].rating`.
- [Admin inference configuration](./admin-inference.md) covers `/api/admin/*` Bearer auth (`401`/`403`/`503`), Start Server authorization and missing manager credentials, removed `PUT /api/settings/inference`, key masking/lifecycle, masked `source=admin_ui` logging, SSRF validation (`400`), `/api/admin/traffic`, and admin RLHF feedback routes.
- [Static SPA assets](./static-assets.md) covers serving `/`, `/about`, shared theme assets, README GIF, `/admin`, `/admin/`, `app.js`, `admin.js`, `styles.css`, and icon (plus `web/build_pages.sh` / `web/dist/`), RLHF markers, removed-control absence, and `404` checks.
- [Browser UI](./browser-ui.md) covers headless Chromium rendering on `/` and `/admin`, author editing and public profile, collapsible dashboard, English default + Vietnamese toggle, theme toggle, composer limits, a stubbed Start Server request, live SSE DOM streaming, thumbs-up/down RLHF feedback UI, minimal `localStorage` + ephemeral reload, SQLite turn ratings and RLHF card/export in `/admin`, and screenshots.
