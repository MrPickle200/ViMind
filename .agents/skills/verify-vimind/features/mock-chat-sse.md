# Mock chat SSE streaming

Mock chat SSE streaming delivers a bilingual token-by-token Server-Sent Events response from `POST /api/chat/completions`, echoes `session_id` in `meta` and persists turns server-side via `CHAT_STORE`, ignores removed/spoofed client fields (`mode`, `base_url`, `server_url`, `api_key`), ends with `meta` and `[DONE]`, and rejects out-of-range sampling parameters.

## Sub-features

- `sse-deltas` streams JSON `type: "delta"` frames over `text/event-stream` (regardless of the `Accept` header).
- `sse-bilingual-mock` returns English (`"Let's solve this linear equation step by step:"` with `x = 5`) for English prompts and Vietnamese (`"Cùng giải phương trình bậc nhất từng bước nhé:"` with `x = 5`) for Vietnamese prompts.
- `sse-meta-session` emits one `type: "meta"` frame containing `backend: "mock"` (or `backend: "fallback"` plus `fallback_reason` if `llama` mode fails before the first delta) and the request's `session_id` (or a server-generated UUID if omitted).
- `sse-done-and-persist` records the turn in `CHAT_STORE` (Supabase when configured, else local SQLite `web/data/chat.db`) and terminates every stream with `data: [DONE]` in a `finally` block.
- `client-override-ignored` ignores extra/removed fields (`mode`, `base_url`, `server_url`, `api_key`) on `ChatCompletionRequest` and uses server-owned `ACTIVE_CONFIG`.
- `sampling-validation` rejects out-of-range `temperature`, `top_p`, `top_k`, `repetition_penalty`, and `max_tokens` with HTTP `422`.

## How to get to it (user POV)

- Type a prompt in the chat composer (or click a suggestion chip) and press `Enter` or click send.
- Send `POST /api/chat/completions` with `Content-Type: application/json` (the endpoint always streams `text/event-stream`).

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Stream bilingual mock prompts and test negative paths.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature mock-chat-sse`. Exit code `0` and `mock-chat-sse.json` report `client_override_ignored: true`, `session_id_echoed: true`, `saw_done: true`, `english_reply_ok: true`, `vietnamese_reply_ok: true`, `invalid_temperature_status: 422`, and `sampling_bounds_422` (all `true`).

## Gotchas

- `stream_mock_completion` sleeps `0.022s` per chunk, so keep HTTP timeouts above `10s`.
- Pre-delta failures in `llama` mode emit mock deltas + `meta.backend: "fallback"` + `fallback_reason` + `[DONE]` instead of an SSE `type: "error"` event; `type: "error"` is only emitted for post-delta or outer-block exceptions.
- `ChatCompletionRequest` no longer defines `server_url` or `api_key`; sending them does not return `400` and does not override `ACTIVE_CONFIG` or write to `web/inference-config.log`.
- Persistence failures in `CHAT_STORE.record_turn()` are logged to stderr and never block `data: [DONE]`.
