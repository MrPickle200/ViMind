# Browser UI (Playwright + Chromium)

Browser UI verifies that the ViMind SPA renders an English-default, ephemeral chat interface on `/` with no engine, admin, or removed controls, supports Vietnamese switching and theme toggling, streams SSE replies into the DOM, stores only `{ settings, selectedModel }` in `localStorage`, and unlocks `/admin` (with `sessionStorage`-only token) to display the SQLite-persisted turn in User Traffic with zero console or page errors.

## Sub-features

- `ui-welcome-en` renders `<html lang="en" data-theme="dark">`, `#welcome-view`, and `.hero-title` (`"What would you like to ask today?"`).
- `ui-removed-controls-absent` confirms `#attach-btn`, `#file-input`, `#attachment-badge`, `#mic-btn`, `#chat-history-list`, `#setting-server-url`, and `#setting-server-api-key` are absent from `/`.
- `ui-theme-toggle` switches `data-theme` from `dark` to `light` and back to `dark`.
- `ui-composer` checks the counter at 3,199 (hidden), 3,200 (visible), 3,600 (near limit) and a 4,001-character paste (capped at 4,000). The UI max-token slider stops at 768.
- `ui-chat-stream-en` submits `"Solve 3x + 7 = 22 step by step."` via `#chat-input` and `#send-btn`, waits for streaming completion (`.typing-cursor` gone), and renders `"Let's solve this linear equation step by step:"` and `"x = 5"`.
- `ui-no-engine-ui` opens `#settings-modal` and confirms neither `body` nor the settings modal contains `llama.cpp`, `llama-server`, `vllm`, or `admin token`.
- `ui-minimal-storage-ephemeral-reload` confirms `localStorage.vimind_chat_state_v1` contains only `{ settings, selectedModel }` (with `settings.lang: "en"` and no `serverUrl`/`apiKey`/`conversations`/`activeChatId`) and reloading `/` returns to `#welcome-view` with `#messages-view.hidden`.
- `ui-vi-selectable` switches `#setting-lang` to `vi`, saves, and verifies `.hero-title` changes to `"Bạn muốn hỏi gì hôm nay?"`.
- `ui-admin-console` navigates to `/admin`, opens `#nav-admin-btn`, unlocks with `VIMIND_ADMIN_TOKEN`, confirms `#admin-inf-mode` is `mock`, `#admin-db-backend-badge` is `SQLITE`, `#admin-cf-badge` is `Not Configured`, `#admin-recent-turns-body` includes `"Solve 3x + 7 = 22 step by step."`, and the token is stored only in `sessionStorage` (never `localStorage`).
- `ui-admin-start` clicks **Start Server**, verifies an authenticated POST with the button disabled, then checks the starting message and enabled button after a stubbed HTTP `202`.
- `ui-clean-console` records zero console errors and zero uncaught page errors.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in Chromium, toggle the theme button, send a prompt, open Settings to switch language, and reload the page (history resets to welcome view).
- Open `http://127.0.0.1:18080/admin`, click `Admin Console`, enter `VIMIND_ADMIN_TOKEN`, and inspect Inference Server and User Traffic.

## Driving it with verify_vimind.py

Preconditions:

- Playwright and Chromium are installed in `/home/daoviet/venvs/vimind`.
- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run browser suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature browser-ui`. Exit code `0` and `browser-ui.json` confirm all assertions above and zero console/page errors.
- **Inspect screenshots.** Open `ui-welcome-dark.png`, `ui-welcome-light.png`, `ui-chat-streamed.png`, `ui-settings-modal.png`, and `ui-admin-console.png` under `/tmp/vimind-verify-evidence/$RUN_ID/`.

- Check `counter_ok`, `token_cap_ok`, `start_ok` and `mocked_start_requests` in `browser-ui.json`.

## Gotchas

- The browser intercepts only the start request. No cloud runtime or manager credential is needed. The separate API drive checks actual route authorization.

- Headless Chromium requires system libraries (`libnspr4`, `libnss3`, `libasound2t64`). If launch fails with missing `.so`, run `sudo /home/daoviet/venvs/vimind/bin/playwright install-deps chromium`.
- The `/admin` browser flow unlocks directly with `VERIFY_ADMIN_TOKEN` (no intentional wrong-token submit) so Chromium does not log an HTTP `403` console error; `401`/`403` auth checks live in `--feature admin-inference`.
- `web/static/index.html` and `web/static/admin.html` reference external Google Fonts; offline environments may log font fetch errors.
