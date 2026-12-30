# Mock chat SSE streaming

Mock chat SSE streaming delivers a bilingual token-by-token Server-Sent Events response from `POST /api/chat/completions`, echoes `session_id` in `meta` and persists turns server-side via `CHAT_STORE`, ignores removed/spoofed client fields (`mode`, `base_url`, `server_url`, `api_key`), ends with `meta` and `[DONE]`, and rejects out-of-range sampling parameters.

## Sub-features

- `sse-deltas` streams JSON `type: "delta"` frames over `text/event-stream` (regardless of the `Accept` header).
- `sse-bilingual-mock` returns English (`"Let's solve this linear equation step by step:"` with `x = 5`) for English prompts and Vietnamese (`"Cùng giải phương trình bậc nhất từng bước nhé:"` with `x = 5`) for Vietnamese prompts.
- `sse-meta-session` emits one `type: "meta"` frame containing `backend: "mock"` (or `backend: "fallback"` plus `fallback_reason` on a recoverable pre-delta inference failure) and the request's `session_id` (or a server-generated UUID if omitted).
- `sse-done-and-persist` records the turn in `CHAT_STORE` (Supabase when configured, else local SQLite `web/data/chat.db`) and terminates every stream with `data: [DONE]` in a `finally` block.
- `client-override-ignored` ignores extra/removed fields (`mode`, `base_url`, `server_url`, `api_key`) on `ChatCompletionRequest` and uses server-owned `ACTIVE_CONFIG`.
- `message-validation` accepts 1–40 messages, each with 1–4,000 characters and nonblank content. At least one must have the user role. Invalid requests return HTTP `422` before streaming.
- `sampling-validation` rejects out-of-range `temperature`, `top_p`, `top_k`, `repetition_penalty`, and `max_tokens` (API range 16–2,048) with HTTP `422`.

## How to get to it (user POV)

- Type a prompt in the chat composer (or click a suggestion chip) and press `Enter` or click send.
- Send `POST /api/chat/completions` with `Content-Type: application/json` (the endpoint streams valid requests as `text/event-stream`).

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080`.
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Stream bilingual mock prompts and test negative paths.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature mock-chat-sse`. Exit code `0` and `mock-chat-sse.json` report `client_override_ignored: true`, `session_id_echoed: true`, `saw_done: true`, `english_reply_ok: true`, `vietnamese_reply_ok: true`, `invalid_temperature_status: 422`, and `sampling_bounds_422` (all `true`).

- Check `invalid_message_status` for five HTTP `422` results. The boundary stream combines 40 messages, a final 4,000-character prompt and `max_tokens=2048`. It must include mock deltas, metadata with a generated session ID and terminal `[DONE]`. A request for 2,049 tokens returns `422`.

## Gotchas

- `stream_mock_completion` sleeps `0.022s` per chunk, so keep HTTP timeouts above `10s`.
- The live suite exercises mock mode. In llama mode the gateway can trim history and set `context_trimmed` on metadata. Context overflow and upstream `BadRequestError` emit an SSE error even before the first delta. Other pre-delta failures can fall back to mock output. Errors after a delta do not restart the response.
- `ChatCompletionRequest` no longer defines `server_url` or `api_key`; sending them does not return `400` and does not override `ACTIVE_CONFIG` or write to `web/inference-config.log`.
- Persistence failures in `CHAT_STORE.record_turn()` are logged to stderr and never block `data: [DONE]`.
