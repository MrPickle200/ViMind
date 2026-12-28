# Static SPA assets

Static SPA assets serve the minimal single-page chat HTML shell, JavaScript client, stylesheet, and brand icon with zero inference engine or admin strings leaked to the page.

## Sub-features

- `index-html` serves `GET /` as `text/html` containing `chat-input`, `send-btn`, `theme-toggle-btn`, and `settings-modal`, and omitting `llama.cpp`, `llama-server`, `vllm`, `inference-modal`, `device-status-pill`, and `setting-admin-token`.
- `app-js` serves `GET /static/app.js` containing `vimind_chat_state_v1`, `/api/chat/completions`, `streamAssistantReply`, and `VIMIND_API_BASE`.
- `styles-css` serves `GET /static/styles.css` as `text/css`.
- `brand-icon` serves `GET /assets/icon.png` as `image/png`.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in a web browser.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Fetch and inspect assets.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature static-assets`. Exit code `0` and `static-assets.json` show `"ok": true`, zero `missing_markers`, and zero `leaked_markers`.

## Gotchas

- Run `--feature browser-ui` alongside `static-assets` to verify actual rendering and interactive behavior in headless Chromium.
