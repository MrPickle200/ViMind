# Browser UI (Playwright + Chromium)

Browser UI verifies that the ViMind SPA renders an English-default, ephemeral chat interface on `/` with no engine, admin, or removed controls, supports Vietnamese switching and theme toggling, streams SSE replies into the DOM with thumbs-up/down RLHF feedback controls, stores only `{ settings, selectedModel }` in `localStorage`, and unlocks `/admin` (with `sessionStorage`-only token) to display SQLite-persisted turn ratings and the RLHF Feedback card/export with zero console or page errors.

## Sub-features

- The welcome wave runs above the composer. The GitHub link targets the project and displays a zero count when the API returns zero.
- About author, Inference Server, User Traffic and RLHF Feedback start collapsed on the normal dashboard. Expand their summaries before interacting.
- The author editor saves a title and achievement via authenticated `PUT /api/admin/author`. Expect 401 without credentials. Check the public profile at `/about`, pause the surface animation and toggle the shared theme while the admin tab is open. The drive restores the snapshot profile after the edit.

- `ui-welcome-en` renders `<html lang="en" data-theme="light">`, `#welcome-view`, and `.hero-title` (`"What would you like to ask today?"`).
- `ui-removed-controls-absent` confirms `#attach-btn`, `#file-input`, `#attachment-badge`, `#mic-btn`, `#chat-history-list`, `#setting-server-url`, and `#setting-server-api-key` are absent from `/`.
- `ui-theme-toggle` switches `data-theme` from `light` to `dark` and back to `light`.
- `ui-composer` checks the counter at 3,199 (hidden), 3,200 (visible), 3,600 (near limit) and a 4,001-character paste (capped at 4,000). The UI max-token slider stops at 768.
- `ui-chat-stream-en` submits `"Solve 3x + 7 = 22 step by step."` via `#chat-input` and `#send-btn`, waits for streaming completion (`.typing-cursor` gone), and renders `"Let's solve this linear equation step by step:"` and `"x = 5"`.
- `ui-feedback-controls` exercises `[data-feedback="up"]` (`PUT /api/feedback` `200`, `aria-pressed="true"`, toggle off via `DELETE /api/feedback/...` `200`) and `[data-feedback="down"]` (`PUT /api/feedback` `200`, inline `.feedback-panel` opens, select `incorrect`, submit comment via `PUT /api/feedback` `200`, panel closes) while confirming `localStorage.vimind_chat_state_v1` contains only the theme preference before saving Settings.
- `ui-no-engine-ui` opens `#settings-modal` and confirms neither `body` nor the settings modal contains `llama.cpp`, `llama-server`, `vllm`, or `admin token`.
- `ui-minimal-storage-ephemeral-reload` saves Settings and confirms `localStorage.vimind_chat_state_v1` contains only `{ settings, selectedModel }` (with `settings.lang: "en"` and no `serverUrl`/`apiKey`/`conversations`/`activeChatId`) and reloading `/` returns to `#welcome-view` with `#messages-view.hidden`.
- `ui-vi-selectable` switches `#setting-lang` to `vi`, saves, and verifies `.hero-title` changes to `"Bạn muốn hỏi gì hôm nay?"`.
- `ui-admin-console` navigates to `/admin`, opens `#nav-admin-btn`, unlocks with `VERIFY_ADMIN_TOKEN`, confirms `#admin-inf-mode` is `mock`, `#admin-db-backend-badge` is `SQLITE`, `#admin-cf-badge` is `Not Configured`, `#admin-recent-turns-body` includes `"Solve 3x + 7 = 22 step by step."` and the `👎 -1` rating badge in the 7th `Rating` column, and the token is stored only in `sessionStorage` (never `localStorage`).
- `ui-admin-feedback-and-export` verifies `#admin-feedback-card` metrics (`#fb-total`, `#fb-negative`), `incorrect` reason pill, comment row in `#admin-feedback-body`, `#admin-feedback-rating` filtering (`positive` hides the negative row, `negative` shows it), and **Export JSONL** downloading a valid `vimind-rlhf-feedback.jsonl` file.
- `ui-admin-start` clicks **Start Server**, verifies an authenticated POST with the button disabled, then checks the starting message and enabled button after a stubbed HTTP `202`.
- `ui-clean-console` records zero console errors and zero uncaught page errors.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in Chromium, toggle the theme button, send a prompt, open Settings to switch language, and reload the page (history resets to welcome view).
- Open `/admin`, click `Admin Console`, enter `VERIFY_ADMIN_TOKEN`, and expand Inference Server, User Traffic (including `Rating`), and RLHF Feedback (filter + Export JSONL).

## Driving it with verify_vimind.py

Preconditions:

- Playwright and Chromium are installed in `/home/daoviet/venvs/vimind`.
- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run browser suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature browser-ui`. Exit code `0` and `browser-ui.json` confirm all assertions above and zero console/page errors.
- **Inspect screenshots.** Open `ui-welcome-dark.png`, `ui-welcome-light.png`, `ui-chat-streamed.png`, `ui-feedback-panel.png`, `ui-settings-modal.png`, `ui-admin-console.png`, `ui-admin-feedback.png`, and `ui-author.png` under `/tmp/vimind-verify-evidence/$RUN_ID/`.

- Check `author_ok`, `theme_only_ok`, `counter_ok`, `token_cap_ok`, `feedback_ui_ok`, `admin_feedback_ok`, `start_ok` and `mocked_start_requests` in `browser-ui.json`.

## Gotchas

- The browser intercepts only the start request. No cloud runtime or manager credential is needed. The separate API drive checks actual route authorization.

- Headless Chromium requires system libraries (`libnspr4`, `libnss3`, `libasound2t64`). If launch fails with missing `.so`, run `sudo /home/daoviet/venvs/vimind/bin/playwright install-deps chromium`.
- The `/admin` browser flow unlocks directly with `VERIFY_ADMIN_TOKEN` (no intentional wrong-token submit) so Chromium does not log an HTTP `403` console error; `401`/`403` auth checks live in `--feature admin-inference`.
- Fonts ship locally. GitHub stars use a stubbed response so external rate limits cannot affect the run.
