# Mock chat SSE streaming

Mock chat SSE streaming delivers a token-by-token Server-Sent Events response from `POST /api/chat/completions`, ignores spoofed `mode`/`base_url` fields, validates user-supplied `server_url` against SSRF rules, falls back cleanly when an upstream `llama-server` fails before emitting any delta, ends with `meta` and `[DONE]`, and rejects out-of-range sampling parameters.

## Sub-features

- `sse-deltas` streams JSON `type: "delta"` frames over `text/event-stream` (regardless of the `Accept` header).
- `sse-meta` emits one `type: "meta"` frame with `backend: "mock"` (or `backend: "fallback"` plus `fallback_reason` if `llama` mode fails before the first delta).
- `sse-done` terminates every stream with `data: [DONE]` in a `finally` block.
- `client-override-ignored` ignores spoofed `mode: "llama"` and `base_url` fields in the request body.
- `server-url-ssrf` accepts optional `server_url` and `api_key`, validates `server_url` with `validate_inference_url` (HTTP `400` on SSRF/invalid URL), only forwards `ACTIVE_CONFIG.api_key` on exact `same_target` match, and appends a masked `source=chat_request` entry to `web/inference-config.log`.
- `sampling-validation` rejects out-of-range `temperature`, `top_p`, `top_k`, `repetition_penalty`, and `max_tokens` with HTTP `422`.

## How to get to it (user POV)

- Type a prompt in the chat composer (or click a suggestion chip) and press `Enter` or click send.
- Send `POST /api/chat/completions` with `Content-Type: application/json` (the endpoint always streams `text/event-stream`).

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Stream mock prompt and test negative paths.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature mock-chat-sse`. Exit code `0` and `mock-chat-sse.json` report `client_override_ignored: true`, `saw_done: true`, `reply_contains_solution: true`, `invalid_temperature_status: 422`, `sampling_bounds_422` (all `true`), and `ssrf_server_url_status: 400`.

## Gotchas

- `stream_mock_completion` sleeps `0.022s` per chunk, so keep HTTP timeouts above `10s`.
- Pre-delta failures in `llama` mode emit mock deltas + `meta.backend: "fallback"` + `fallback_reason` + `[DONE]` instead of an SSE `type: "error"` event; `type: "error"` is only emitted for post-delta or outer-block exceptions.
- Passing a non-empty valid `server_url` appends a masked line to the gitignored `web/inference-config.log` in the repo directory.
