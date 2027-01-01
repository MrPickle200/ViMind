# RLHF user feedback

RLHF user feedback lets users rate completed assistant responses (`+1` thumbs up or `-1` thumbs down) with an optional reason tag and note, persists ratings in `message_feedback` linked to `chat_messages(id)`, and exposes filtered summaries, turn ratings, and JSONL export to authenticated admins.

## Sub-features

- `feedback-message-id` emits `meta.message_id` on every completed SSE stream and persists that exact ID as `chat_messages.id` on the assistant row.
- `feedback-upsert-idempotent` accepts `PUT /api/feedback` (`message_id`, `session_id`, `rating` in `{-1, 1}`, optional `reason` in `incorrect`/`unhelpful`/`incomplete`/`off_topic`/`formatting`/`other`, optional `comment` up to 1,000 chars), derives `model` and `backend` from the stored `chat_messages` row (ignoring spoofed fields), and updates in place while preserving `created_at`.
- `feedback-validation-and-ownership` returns HTTP `404` when `message_id` does not match an `assistant` row for `session_id`, and HTTP `422` for invalid `rating`, unknown `reason`, blank identifiers, or comments over 1,000 characters.
- `feedback-delete` deletes a rating via `DELETE /api/feedback/{message_id}?session_id=...` (`200` with `{"ok": true, "deleted": true}` on match, `400` if blank, `404` on mismatch or repeat delete). CORS preflight allows `DELETE`.
- `admin-feedback-summary` requires Bearer auth on `GET /api/admin/feedback?days=7&rating=all&limit=50`, computes `total`, `positive`, `negative`, `positive_rate`, and `by_reason` across the full `days` window, filters `recent_feedback` by `rating`, and pairs each item with its preceding user prompt preview.
- `admin-feedback-export` requires Bearer auth on `GET /api/admin/feedback/export?days=30&rating=all&limit=5000` and returns `application/x-ndjson` (`vimind-rlhf-feedback.jsonl`) with full `prompt`, `response`, `rating`, `reason`, `comment`, `model`, `backend`, `message_id`, `session_id`, `created_at`, and `updated_at`.
- `traffic-turn-rating` attaches `rating` (`1`, `-1`, or `null`) to each item in `GET /api/admin/traffic`'s `storage.recent_turns`.

## How to get to it (user POV)

- On `/`, wait for an assistant reply to finish streaming, then click the thumbs-up or thumbs-down button in `.msg-actions-bar`. Clicking thumbs-down saves `-1` immediately and opens `.feedback-panel` for optional reason chips and a note; clicking the active button again removes the rating.
- On `/admin`, unlock with `VIMIND_ADMIN_TOKEN`, check the `Rating` column in Recent Turns, filter ratings in the **RLHF Feedback** card, and click **Export JSONL** to download `vimind-rlhf-feedback.jsonl`.
- Call `PUT /api/feedback`, `DELETE /api/feedback/{message_id}?session_id=...`, `GET /api/admin/feedback`, and `GET /api/admin/feedback/export` directly over HTTP.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080` (uses local SQLite `web/data/chat.db`).
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run RLHF API suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature rlhf-feedback`. Exit code `0` and `rlhf-feedback.json` verify `sse_message_id_ok`, `upsert_create_ok`, `upsert_update_idempotent_ok`, `spoof_ignored_ok`, `not_found_404_ok`, `validation_422_ok`, `admin_auth_ok`, `admin_summary_ok`, `admin_filter_ok`, `export_jsonl_ok`, `traffic_rating_ok`, and `delete_lifecycle_ok`.
- **Inspect exported sample.** Check `rlhf-feedback.jsonl` under `/tmp/vimind-verify-evidence/$RUN_ID/`.
- **Unit test coverage.** Run `/home/daoviet/venvs/vimind/bin/python3 -m unittest web.test_feedback` from the repository root for multi-turn pairing and full-text export tests against a temporary SQLite database.

## Gotchas

- `verify_vimind.py` drives local SQLite only; live Supabase requires applying `supabase/migrations/20261231090000_add_message_feedback.sql`. In `SupabaseChatStore.summarize()`, feedback lookup failures are caught so `/api/admin/traffic` still returns turns with `rating: null` if the migration is absent.
- `rlhf-feedback` deletes its synthetic feedback row at the end of its drive so subsequent `browser-ui` runs start with a clean feedback table.
- Client feedback state lives in memory on each message object and is never written to `localStorage.vimind_chat_state_v1`.
- In `/admin`, clicking **Export JSONL** sends the current `#admin-traffic-days` value (default `7` in the UI), whereas the API route itself defaults to `days=30`.
