# Static SPA assets

Static SPA assets serve the web chat HTML shell, JavaScript client, stylesheet, and brand icon with the expected MIME types and core `llama.cpp` / admin DOM handles.

## Sub-features

- `index-html` serves `GET /` as `text/html` containing `chat-input`, `send-btn`, `theme-toggle-btn`, `settings-modal`, `inference-modal`, `setting-admin-token`, and `setting-base-url`.
- `app-js` serves `GET /static/app.js` containing `vimind_chat_state_v1`, `/api/chat/completions`, `streamAssistantReply`, and `/api/admin/inference`.
- `styles-css` serves `GET /static/styles.css` containing `mode-live`.
- `brand-icon` serves `GET /assets/icon.png` as `image/png`.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in a web browser.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Fetch and inspect assets.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature static-assets`. Exit code `0` and `static-assets.json` show `"ok": true` with zero `missing_markers`.

## Gotchas

- Run `--feature browser-ui` alongside `static-assets` to verify actual rendering and interactive behavior in headless Chromium.
