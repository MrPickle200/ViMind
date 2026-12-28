# Mock chat SSE streaming

Mock chat SSE streaming delivers a token-by-token Server-Sent Events response from `/api/chat/completions`, ignores client attempts to override server `mode` or `base_url`, ends with `meta` and `[DONE]`, and rejects out-of-range sampling parameters.

## Sub-features

- `sse-deltas` streams JSON `type: "delta"` frames over `text/event-stream`.
- `sse-meta` emits exactly one `type: "meta"` frame with `backend: "mock"`.
- `sse-done` terminates the stream with `data: [DONE]`.
- `client-override-ignored` ignores spoofed `mode: "llama"` and `base_url` fields in the public request body.
- `sampling-validation` rejects `temperature: 9.9` with HTTP `422`.

## How to get to it (user POV)

- Type a prompt in the chat composer (or click a suggestion chip) and press `Enter` or click send.
- Send `POST /api/chat/completions` over HTTP with `Accept: text/event-stream`.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Stream mock prompt and test negative paths.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature mock-chat-sse`. Exit code `0` and `mock-chat-sse.json` report `client_override_ignored: true`, `saw_done: true`, `reply_contains_solution: true`, and `invalid_temperature_status: 422`.

## Gotchas

- `stream_mock_completion` sleeps `0.022s` per chunk, so keep HTTP timeouts above `10s`.
