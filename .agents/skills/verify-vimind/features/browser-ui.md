# Browser UI (Playwright + Chromium)

Browser UI verifies that the ViMind SPA renders a clean single-page chat interface in headless Chromium with no inference engine or admin text, toggles Light/Dark themes, streams an SSE response into the DOM, persists conversations in `localStorage` across reload, and emits zero console or page errors.

## Sub-features

- `ui-welcome` renders `#welcome-view` and `.hero-title` in default dark theme.
- `ui-theme-toggle` switches `data-theme` from `dark` to `light` and back to `dark`.
- `ui-chat-stream` submits a prompt via `#chat-input` and `#send-btn`, waits for streaming completion (`.typing-cursor` gone), and renders `x = 5`.
- `ui-no-engine-ui` opens `#settings-modal` and confirms neither `body` nor the settings modal contains `llama.cpp`, `llama-server`, `vllm`, or `admin token`.
- `ui-persistence` keeps the conversation in `localStorage.vimind_chat_state_v1` across `page.reload()`.
- `ui-clean-console` records zero console errors and zero uncaught page errors.

## How to get to it (user POV)

- Open `http://127.0.0.1:18080/` in Chromium, toggle the theme button, send a message, open Settings, and reload the page.

## Driving it with verify_vimind.py

Preconditions:

- Playwright (`playwright`) and Chromium are installed in `/home/daoviet/venvs/vimind`.
- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run browser suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature browser-ui`. Exit code `0` and `browser-ui.json` confirm `no_engine_ui: true`, theme toggle, streamed answer, persistence, and zero errors.
- **Inspect screenshots.** Open `ui-welcome-dark.png`, `ui-welcome-light.png`, `ui-chat-streamed.png`, and `ui-settings-modal.png` under `/tmp/vimind-verify-evidence/$RUN_ID/`.

## Gotchas

- Headless Chromium requires system libraries (`libnspr4`, `libnss3`, `libasound2t64`). If launch fails with missing `.so`, run `sudo /home/daoviet/venvs/vimind/bin/playwright install-deps chromium`.
