# Static SPA assets

Static SPA assets serve the minimal single-page chat HTML shell, JavaScript client, stylesheet, and brand icon with zero inference engine, admin, or Pages-injected API base strings leaked on FastAPI `/`.

## Sub-features

- `index-html` serves `GET /` as `text/html` containing `chat-input`, `send-btn`, `theme-toggle-btn`, `settings-modal`, `setting-server-url`, and `setting-server-api-key`, and omitting `llama.cpp`, `llama-server`, `vllm`, `inference-modal`, `device-status-pill`, `setting-admin-token`, and `window.VIMIND_API_BASE`.
- `app-js` serves `GET /static/app.js` with `javascript` in `content-type`, containing `vimind_chat_state_v1`, `/api/chat/completions`, `streamAssistantReply`, and `VIMIND_API_BASE`.
- `styles-css` serves `GET /static/styles.css` as `text/css`.
- `brand-icon` serves `GET /assets/icon.png` as `image/png`.
- `missing-assets-404` returns HTTP `404` for `/static/does-not-exist.js` and `/assets/missing.png`.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in a web browser.
- For split-origin Cloudflare Pages hosting, run `web/build_pages.sh` to generate `web/dist/` with `<script>window.VIMIND_API_BASE = "...";</script>` injected before `/static/app.js` in `web/dist/index.html`.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Fetch and inspect assets.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature static-assets`. Exit code `0` and `static-assets.json` show `"ok": true`, zero `missing_markers`, zero `leaked_markers`, `missing_js_404: true`, and `missing_asset_404: true`.

## Gotchas

- Run `--feature browser-ui` alongside `static-assets` to verify actual rendering and interactive behavior in headless Chromium.
- `web/dist/` is generated and gitignored; FastAPI serves directly from `web/static/` and `web/assets/`.
