# Static SPA assets

Static SPA assets serve the minimal English-default user chat HTML shell (`/`), the separate admin console HTML shell (`/admin` and `/admin/`), JavaScript clients, stylesheet, and brand icon with zero inference engine, admin, Pages-injected API base, or removed-control markup leaked on `/`.

## Sub-features

- `/about` serves the author profile with `author.js`, `author.css` and the shared theme. The storage key `vimind_chat_state_v1` lives in `/static/theme.js`. Both stylesheets import `theme.css`. The README demo is served at `/assets/demo.gif`.

- `index-html` serves `GET /` as `text/html` containing `<html lang="en" data-theme="light">`, `What would you like to ask today?`, `chat-input`, `send-btn`, `theme-toggle-btn`, and `settings-modal`, while omitting engine/admin/Pages tokens (`llama.cpp`, `llama-server`, `vllm`, `inference-modal`, `device-status-pill`, `setting-admin-token`, `window.VIMIND_API_BASE`, `admin-panel`, `admin-token-input`) and removed controls (`attach-btn`, `file-input`, `attachment-badge`, `mic-btn`, `chat-history-list`, `setting-server-url`, `setting-server-api-key`).
- `admin-html` serves `GET /admin` and `GET /admin/` as `text/html` containing `admin-panel`, `admin-auth-form`, `admin-token-input`, `admin-inference-form`, `admin-inf-start-btn`, `admin-traffic-card`, `admin-recent-turns-body`, `<th>Rating</th>`, `admin-feedback-card`, `admin-feedback-rating`, `admin-feedback-export-btn`, `admin-feedback-body`, and `/static/admin.js`.
- `app-js` serves `GET /static/app.js` with `javascript` in `content-type`, containing `ViMindTheme`, `/api/chat/completions`, `streamAssistantReply`, `VIMIND_API_BASE`, `session_id`, `/api/feedback`, `feedback-panel`, `feedback-btn`, and `data-feedback`, and omitting `/api/settings/inference`, `setting-server-url`, and `setting-server-api-key`.
- `admin-js` serves `GET /static/admin.js` with `javascript` in `content-type`, containing `/api/admin/inference/start`, `/api/admin/traffic`, `/api/admin/feedback`, `/api/admin/feedback/export`, `rating-badge`, and `vimind_admin_token`.
- `styles-css` and `brand-icon` serve `/static/styles.css` (`text/css`) and `/assets/icon.png` (`image/png`).
- `pages-build` verifies all three HTML outputs reference content-hashed assets, inject the API base before the application script and have matching no-cache routes in `_headers`.
- `missing-assets-404` returns HTTP `404` for `/static/does-not-exist.js` and `/assets/missing.png`.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` for the user chat SPA or `http://127.0.0.1:18080/admin` for the admin console.
- For split-origin Cloudflare Pages hosting, run `web/build_pages.sh` to generate `web/dist/index.html`, `web/dist/admin.html`, and `web/dist/admin/index.html` with `<script>window.VIMIND_API_BASE = "...";</script>` injected before `/static/app.js`. The build also injects the API base before hashed `author.js` in `web/dist/about/index.html`.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Fetch and inspect assets.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature static-assets`. Exit code `0` and `static-assets.json` show `"ok": true`, zero `missing_markers`, zero `leaked_markers`, `missing_js_404: true`, and `missing_asset_404: true`.

- Check that every `pages` entry is true. The harness runs the build script with Bash and `python3` on a temporary copy, using `https://api.example.invalid` as the test base. It leaves `web/dist/` untouched.

## Gotchas

- Run `--feature browser-ui` alongside `static-assets` to verify actual rendering and interactive behavior in headless Chromium.
- `web/dist/` is generated and gitignored; FastAPI serves directly from `web/static/` and `web/assets/`.
