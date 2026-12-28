# Admin inference configuration

Admin inference configuration lets an authenticated admin inspect, test, and update the server-owned `llama.cpp` (`llama-server`) endpoint URL and API key at runtime while blocking unauthenticated callers and SSRF targets.

## Sub-features

- `admin-auth-required` returns HTTP `401` without a Bearer token and HTTP `403` with a wrong token.
- `admin-key-masked` returns `has_api_key` without echoing the raw `api_key`.
- `ssrf-metadata-blocked` rejects `http://169.254.169.254/latest/meta-data` with HTTP `400`.
- `ssrf-loopback-blocked` rejects `http://` and loopback targets (`127.0.0.1`) with HTTP `400` when `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`.

## How to get to it (user POV)

- Open Settings, enter `Admin Token`, `llama-server Base URL`, and optional `Inference API Key`, then click `Test URL (Admin)` or `Lưu cài đặt`.
- Call `GET /api/admin/inference`, `PUT /api/admin/inference`, or `POST /api/admin/inference/test` with `Authorization: Bearer <VIMIND_ADMIN_TOKEN>`.

## Driving it with verify_vimind.py

Preconditions:

- Isolated server launched via `verify_vimind.py launch --run-id "$RUN_ID" --port 18080` (sets `VIMIND_ADMIN_TOKEN` and `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=0`).
- `verify_vimind.py doctor --run-id "$RUN_ID"` exits `0`.

- **Run admin & SSRF suite.** Run `/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind/scripts/verify_vimind.py drive --run-id "$RUN_ID" --feature admin-inference`. Exit code `0` and `admin-inference.json` confirm `401`, `403`, `200` (masked key), and `400` on metadata and loopback URLs.

## Gotchas

- In local development against a local `llama-server` on `http://127.0.0.1:8000/v1`, set `VIMIND_ALLOW_PRIVATE_INFERENCE_URL=1`. Keep it `0` in production so SSRF protection enforces HTTPS-only public hosts.
- When `VIMIND_ADMIN_TOKEN` is unset on the server, `/api/admin/*` fails closed with HTTP `503` unless `VIMIND_ALLOW_LOCAL_ADMIN=1`.
