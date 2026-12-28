---
name: verify-vimind-formal
description: "Formally verify ViMind's highest-risk contracts with Z3: (1) SSE stream termination and sampling-bound guarantees in web/server.py, and (2) single-stream-owner concurrency safety in web/static/app.js. Use when modifying web/server.py, web/vllm_client.py, or web/static/app.js streaming, abort, delete, or validation logic."
---

# Formally verify ViMind

This skill runs a Z3-backed verifier (`.agents/skills/verify-vimind-formal/scripts/check_formal.py`) directly against the real source files in this repo. It uses `z3-solver` from `/home/daoviet/venvs/vimind/bin/python3` (`z3 4.15.4` verified at generation time; no Java/TLA+/Lean install required).

## Coverage record

- **Last confirmed sync commit:** `fe96a6f` (`feat(web): center the welcome composer and refresh responsive chat UI`)
- **Check 1 — `sse-termination`**
  - Covered files/functions:
    - `web/server.py`: `ChatCompletionRequest`, `chat_completions`, `event_stream`
    - `web/llama_client.py`: `DEFAULT_INFERENCE_CONFIG`, `validate_inference_url` (for cross-checking gateway defaults & SSRF guard)
  - Plain-English property: Every accepted `/api/chat/completions` request catches generator errors into an SSE `type: "error"` payload and **always** emits `data: [DONE]\n\n` before ending, even when the generator raises; sampling fields stay within documented bounds (`temperature` in `[0.0, 2.0]`, `top_p` in `[0.05, 1.0]`, `top_k` in `[1, 200]`, `repetition_penalty` in `[0.8, 2.0]`, `max_tokens` in `[16, 2048]`).
  - Harm if broken: Clients hang waiting for `[DONE]`, uncaught exceptions abort chunked responses silently, or invalid sampling values reach `llama-server`.
- **Check 2 — `stream-ownership`**
  - Covered files/functions:
    - `web/static/app.js`: `deleteConversation`, `startNewChat`, `sendMessage`, `regenerateLastTurn`, `streamAssistantReply`, `composerForm` submit handler
  - Plain-English property: While a newer reply stream is still running, the `finally` cleanup of an aborted or superseded stream must never clear `activeAbortController` or reset streaming UI state (`setStreamingUi(false)`), and two streams must never run concurrently.
  - Harm if broken: Clicking Stop / New chat / Delete and immediately sending a new message lets the old request's `finally` clear the new request's abort controller, unlock the composer, and spawn overlapping streams that corrupt `state.conversations`.

Check whether your change touched any covered file or function:

```bash
git diff fe96a6f --name-only -- web/server.py web/vllm_client.py web/static/app.js
```

## How to run

Run both checks (default):

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind-formal/scripts/check_formal.py --check all
```

Run a single check:

```bash
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind-formal/scripts/check_formal.py --check sse-termination
/home/daoviet/venvs/vimind/bin/python3 .agents/skills/verify-vimind-formal/scripts/check_formal.py --check stream-ownership
```

Exit code `0` means every requested check proved its property within the stated bounds (`UNSAT` on the negation). Exit code `1` means Z3 found a counterexample (`SAT`), printed step-by-step in code terms.

## Known baseline status (after `stream-ownership` fix)

- `sse-termination`: **PASS** (`UNSAT` — no counterexample exists under the AST-extracted control flow and sampling bounds).
- `stream-ownership`: **PASS** (`UNSAT` — `streamAssistantReply` captures a local `const controller = new AbortController()` and guards clearing `activeAbortController` / `setStreamingUi(false)` with `if (activeAbortController === controller)`).

## Interpreting failures (real bug vs. modeling error)

1. Read the counterexample trace printed by `check_formal.py` together with the `extracted` JSON object.
2. Open the exact file and function named in the coverage record above.
3. Ask whether the `extracted` flags match the real code:
   - If the code genuinely lacks the guard (e.g. removed `finally: yield "data: [DONE]\n\n"` or unguarded `activeAbortController = null`), it is a **real bug** — fix the code or report the finding, never weaken the check.
   - If a refactor changed syntax (e.g. renamed the controller variable, moved the `try/except/finally` helper, or wrapped the abort check in a helper function) while preserving the exact invariant, it is a **modeling/extraction error** — update `check_formal.py`'s extractor to recognize the new structure, test it on a broken scratch variant, then re-run.

## Scope and bounds

- `sse-termination`: Exhaustive over all 3 outcome classes (`normal`, `empty`, `exception`) and all real-valued/integer sampling inputs against `ChatCompletionRequest` `Field(ge=..., le=...)` metadata extracted via Python `ast`. Does **not** verify network-level TCP drops, ASGI server crashes, or `vllm` engine internals.
- `stream-ownership`: Z3 Bounded Model Checking up to **6 steps** and **3 concurrent stream slots** (`S1`, `S2`, `S3`). Does **not** model SSE chunk parsing inside a single stream, browser `localStorage` quota errors, or multi-tab races across separate browser windows.
- Tool choice: **Z3 4.15.4** (`z3-solver`) was chosen because it is already installed in `/home/daoviet/venvs/vimind/bin/python3`, whereas `tlc`/Java and Lean are absent. For cross-step protocol exploration beyond 3 streams or multi-tab behavior, a TLA+ model would be a future option.

## Updating the sync commit

Only advance `fe96a6f` in this file after confirming both:
1. Every function in the coverage record matches what `check_formal.py` inspects.
2. `check_formal.py` still catches a broken variant of each property you expect to pass.

To bring this skill back in line after later commits changed covered files without rechecking, run `/maintain-formal-verification-skill`.
