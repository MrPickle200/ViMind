#!/usr/bin/env python3
"""Z3 formal verifier for ViMind SSE termination and JS stream ownership."""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any

import z3

REPO_ROOT = Path(__file__).resolve().parents[4]
SERVER_PY = REPO_ROOT / "web" / "server.py"
APP_JS = REPO_ROOT / "web" / "static" / "app.js"

# Expected safe sampling bounds documented on ChatCompletionRequest.
EXPECTED_BOUNDS: dict[str, tuple[float | int, float | int, bool]] = {
    "temperature": (0.0, 2.0, True),
    "top_p": (0.05, 1.0, True),
    "top_k": (1, 200, False),
    "repetition_penalty": (0.8, 2.0, True),
    "max_tokens": (16, 2048, False),
}


def _const_number(node: ast.AST | None) -> float | int | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _const_number(node.operand)
        if inner is not None:
            return -inner
    return None


def _extract_server_facts(path: Path) -> dict[str, Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    has_try = False
    catches_exception = False
    emits_error_on_except = False
    has_finally_done = False
    bounds: dict[str, dict[str, float | int | None]] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "ChatCompletionRequest":
            for stmt in node.body:
                if not isinstance(stmt, ast.AnnAssign) or not isinstance(stmt.target, ast.Name):
                    continue
                fname = stmt.target.id
                if fname not in EXPECTED_BOUNDS:
                    continue
                ge_val = None
                le_val = None
                if isinstance(stmt.value, ast.Call) and getattr(stmt.value.func, "id", None) == "Field":
                    for kw in stmt.value.keywords:
                        if kw.arg == "ge":
                            ge_val = _const_number(kw.value)
                        elif kw.arg == "le":
                            le_val = _const_number(kw.value)
                bounds[fname] = {"ge": ge_val, "le": le_val}

        if isinstance(node, ast.AsyncFunctionDef) and node.name == "event_stream":
            for stmt in node.body:
                if isinstance(stmt, ast.Try):
                    has_try = True
                    for handler in stmt.handlers:
                        is_catch_all = handler.type is None or (
                            isinstance(handler.type, ast.Name) and handler.type.id in {"Exception", "BaseException"}
                        )
                        if is_catch_all:
                            catches_exception = True
                            src = ast.unparse(handler)
                            if "error" in src and "yield" in src:
                                emits_error_on_except = True
                    finally_src = "\n".join(ast.unparse(s) for s in stmt.finalbody)
                    if "yield" in finally_src and "[DONE]" in finally_src:
                        has_finally_done = True

    return {
        "has_try": has_try,
        "catches_exception": catches_exception,
        "emits_error_on_except": emits_error_on_except,
        "has_finally_done": has_finally_done,
        "bounds": bounds,
    }


def check_sse_termination() -> dict[str, Any]:
    facts = _extract_server_facts(SERVER_PY)
    s = z3.Solver()

    # Outcomes: 0 = normal deltas + meta, 1 = empty stream, 2 = generator raises
    outcome = z3.Int("outcome")
    s.add(outcome >= 0, outcome <= 2)

    has_try = z3.BoolVal(facts["has_try"])
    catches_exc = z3.BoolVal(facts["catches_exception"])
    emits_err = z3.BoolVal(facts["emits_error_on_except"])
    finally_done = z3.BoolVal(facts["has_finally_done"])

    exc_uncaught = z3.And(outcome == 2, z3.Not(z3.And(has_try, catches_exc)))
    exc_silent = z3.And(outcome == 2, z3.Not(emits_err))
    missing_done = z3.Or(
        z3.And(outcome != 2, z3.Not(finally_done)),
        z3.And(outcome == 2, z3.Or(exc_uncaught, z3.Not(finally_done))),
    )

    # Check sampling bounds with Z3 reals/ints
    bound_violations = []
    for fname, (exp_lo, exp_hi, is_real) in EXPECTED_BOUNDS.items():
        actual = facts["bounds"].get(fname)
        v = z3.Real(fname) if is_real else z3.Int(fname)
        if actual is None or actual["ge"] is None or actual["le"] is None:
            bound_violations.append(z3.BoolVal(True))
        else:
            ge_v = z3.RealVal(str(actual["ge"])) if is_real else z3.IntVal(int(actual["ge"]))
            le_v = z3.RealVal(str(actual["le"])) if is_real else z3.IntVal(int(actual["le"]))
            lo_e = z3.RealVal(str(exp_lo)) if is_real else z3.IntVal(int(exp_lo))
            hi_e = z3.RealVal(str(exp_hi)) if is_real else z3.IntVal(int(exp_hi))
            # Exists an accepted value outside the documented safe range
            accepted = z3.And(v >= ge_v, v <= le_v)
            outside = z3.Or(v < lo_e, v > hi_e)
            bound_violations.append(z3.And(accepted, outside))

    bad_state = z3.Or(exc_uncaught, exc_silent, missing_done, *bound_violations)
    s.add(bad_state)

    result = s.check()
    if result == z3.unsat:
        return {
            "check": "sse-termination",
            "status": "PASS",
            "file": "web/server.py",
            "extracted": facts,
            "proof": "Z3 proved UNSAT: no outcome or sampling input violates SSE termination or bounds.",
        }

    m = s.model()
    out_val = m.eval(outcome).as_long()
    out_names = {0: "normal_stream", 1: "empty_stream", 2: "generator_exception"}
    reasons: list[str] = []
    if z3.is_true(m.eval(exc_uncaught)):
        reasons.append("generator exception escapes event_stream uncaught")
    if z3.is_true(m.eval(exc_silent)):
        reasons.append("generator exception does not yield an SSE error event")
    if z3.is_true(m.eval(missing_done)):
        reasons.append("event_stream can exit without yielding data: [DONE]")
    for fname, (exp_lo, exp_hi, is_real) in EXPECTED_BOUNDS.items():
        actual = facts["bounds"].get(fname)
        if actual is None or actual["ge"] is None or actual["le"] is None:
            reasons.append(f"ChatCompletionRequest.{fname} missing ge/le Field bound")
        else:
            sym = z3.Real(fname) if is_real else z3.Int(fname)
            val = m.eval(sym, model_completion=False)
            if val is not None and not isinstance(val, (z3.ArithRef,)):
                reasons.append(f"ChatCompletionRequest.{fname}={val} accepted outside [{exp_lo}, {exp_hi}]")

    return {
        "check": "sse-termination",
        "status": "FAIL",
        "file": "web/server.py",
        "extracted": facts,
        "counterexample": {
            "outcome": out_names.get(out_val, str(out_val)),
            "reasons": reasons,
        },
    }


def _extract_js_function(src: str, fn_name: str) -> str:
    m = re.search(rf"(?:async\s+)?function\s+{re.escape(fn_name)}\s*\([^)]*\)\s*\{{", src)
    if not m:
        return ""
    start = m.start()
    depth = 0
    for i in range(m.end() - 1, len(src)):
        ch = src[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start : i + 1]
    return ""


def _extract_app_js_facts(path: Path) -> dict[str, Any]:
    src = path.read_text(encoding="utf-8")
    fn = _extract_js_function(src, "streamAssistantReply")
    finally_match = re.search(r"\}\s*finally\s*\{([\s\S]*)\}\s*\}$", fn)
    finally_body = finally_match.group(1) if finally_match else ""

    captures_local_controller = bool(
        re.search(r"const\s+(\w+)\s*=\s*new\s+AbortController\(\)", fn)
    )
    local_var = None
    m_local = re.search(r"const\s+(\w+)\s*=\s*new\s+AbortController\(\)", fn)
    if m_local:
        local_var = m_local.group(1)

    assigns_local_to_global = bool(
        local_var and re.search(rf"activeAbortController\s*=\s*{re.escape(local_var)}\b", fn)
    )
    clears_global_in_finally = bool(re.search(r"activeAbortController\s*=\s*null", finally_body))
    guards_clear_with_owner = bool(
        captures_local_controller
        and assigns_local_to_global
        and local_var
        and re.search(rf"if\s*\(\s*activeAbortController\s*===\s*{re.escape(local_var)}\s*\)", finally_body)
    )
    guards_render_with_owner = bool(
        captures_local_controller
        and local_var
        and re.search(rf"if\s*\(\s*activeAbortController\s*===\s*{re.escape(local_var)}[\s\S]*renderActiveChat", finally_body)
    )

    return {
        "found_streamAssistantReply": bool(fn),
        "captures_local_controller": captures_local_controller,
        "assigns_local_to_global": assigns_local_to_global,
        "clears_global_in_finally": clears_global_in_finally,
        "guards_clear_with_owner": guards_clear_with_owner,
        "guards_render_with_owner": guards_render_with_owner,
    }


def check_stream_ownership() -> dict[str, Any]:
    facts = _extract_app_js_facts(APP_JS)
    owner_guarded = facts["guards_clear_with_owner"]

    # Bounded model check: K=6 transitions, N=3 stream slots (1, 2, 3; 0 = None)
    K = 6
    N = 3
    s = z3.Solver()

    # State variables per step t in [0..K]
    # slot status: 0=idle, 1=running, 2=pending_finally, 3=done
    st = [[z3.Int(f"st_{t}_{sid}") for sid in range(1, N + 1)] for t in range(K + 1)]
    ctrl = [z3.Int(f"ctrl_{t}") for t in range(K + 1)]  # 0=null, 1..N=owner stream id
    ui_streaming = [z3.Bool(f"ui_{t}") for t in range(K + 1)]
    act = [z3.Int(f"act_{t}") for t in range(K)]  # action taken at step t
    arg = [z3.Int(f"arg_{t}") for t in range(K)]  # stream id argument

    # Actions:
    # 0 = start(sid)         [requires ctrl == 0 and st[sid] == idle]
    # 1 = cancel_active()    [requires ctrl != 0; aborts owner -> pending_finally, sets ctrl=0, ui=False]
    # 2 = run_finally(sid)   [requires st[sid] in {running, pending_finally}]
    for sid in range(1, N + 1):
        s.add(st[0][sid - 1] == 0)
    s.add(ctrl[0] == 0)
    s.add(ui_streaming[0] == False)

    for t in range(K):
        step_clauses = []

        # start(sid)
        for sid in range(1, N + 1):
            pre = z3.And(act[t] == 0, arg[t] == sid, ctrl[t] == 0, st[t][sid - 1] == 0)
            eff = [
                ctrl[t + 1] == sid,
                ui_streaming[t + 1] == True,
                st[t + 1][sid - 1] == 1,
            ]
            for other in range(1, N + 1):
                if other != sid:
                    eff.append(st[t + 1][other - 1] == st[t][other - 1])
            step_clauses.append(z3.And(pre, *eff))

        # cancel_active() — matches Stop submit, startNewChat(), deleteConversation()
        pre_cancel = z3.And(act[t] == 1, arg[t] == ctrl[t], ctrl[t] != 0)
        eff_cancel = [ctrl[t + 1] == 0, ui_streaming[t + 1] == False]
        for sid in range(1, N + 1):
            eff_cancel.append(
                st[t + 1][sid - 1] == z3.If(ctrl[t] == sid, 2, st[t][sid - 1])
            )
        step_clauses.append(z3.And(pre_cancel, *eff_cancel))

        # run_finally(sid) — matches streamAssistantReply finally block
        for sid in range(1, N + 1):
            pre_fin = z3.And(
                act[t] == 2,
                arg[t] == sid,
                z3.Or(st[t][sid - 1] == 1, st[t][sid - 1] == 2),
            )
            if owner_guarded:
                next_ctrl = z3.If(ctrl[t] == sid, 0, ctrl[t])
                next_ui = z3.If(ctrl[t] == sid, False, ui_streaming[t])
            elif facts["clears_global_in_finally"]:
                # Exact current app.js behavior: unconditionally clears shared controller and UI
                next_ctrl = 0
                next_ui = False
            else:
                next_ctrl = ctrl[t]
                next_ui = ui_streaming[t]

            eff_fin = [
                ctrl[t + 1] == next_ctrl,
                ui_streaming[t + 1] == next_ui,
                st[t + 1][sid - 1] == 3,
            ]
            for other in range(1, N + 1):
                if other != sid:
                    eff_fin.append(st[t + 1][other - 1] == st[t][other - 1])
            step_clauses.append(z3.And(pre_fin, *eff_fin))

        s.add(z3.Or(*step_clauses))

    # Bad property: either (a) a live stream loses ownership/UI, or (b) 2+ streams run concurrently
    bad_states = []
    for t in range(K + 1):
        live_count = z3.Sum([z3.If(st[t][sid - 1] == 1, 1, 0) for sid in range(1, N + 1)])
        clobbered = z3.Or(
            *[
                z3.And(st[t][sid - 1] == 1, z3.Or(ctrl[t] != sid, z3.Not(ui_streaming[t])))
                for sid in range(1, N + 1)
            ]
        )
        overlap = live_count >= 2
        bad_states.append(z3.Or(clobbered, overlap))

    s.add(z3.Or(*bad_states))

    if s.check() == z3.unsat:
        return {
            "check": "stream-ownership",
            "status": "PASS",
            "file": "web/static/app.js",
            "bounds": {"max_steps": K, "streams": N},
            "extracted": facts,
            "proof": "Z3 BMC proved UNSAT: no interleaving within 6 steps and 3 streams clobbers ownership or overlaps streams.",
        }

    # Find shortest counterexample trace length
    m = s.model()
    for step_limit in range(1, K + 1):
        s_short = z3.Solver()
        s_short.add(s.assertions())
        # Constrain violation to occur at or before step_limit
        s_short.add(z3.Or(*bad_states[: step_limit + 1]))
        if s_short.check() == z3.sat:
            m = s_short.model()
            trace_len = step_limit
            break
    else:
        trace_len = K

    act_names = {0: "start_stream", 1: "cancel_or_delete", 2: "run_finally"}
    st_names = {0: "idle", 1: "running", 2: "pending_finally", 3: "done"}
    trace = []
    for t in range(trace_len):
        a = m.eval(act[t]).as_long()
        sid = m.eval(arg[t]).as_long()
        after_ctrl = m.eval(ctrl[t + 1]).as_long()
        after_ui = z3.is_true(m.eval(ui_streaming[t + 1]))
        after_st = {f"S{i}": st_names[m.eval(st[t + 1][i - 1]).as_long()] for i in range(1, N + 1)}
        trace.append(
            {
                "step": t + 1,
                "action": f"{act_names[a]}(S{sid})",
                "after": {
                    "activeAbortController": f"S{after_ctrl}" if after_ctrl else "null",
                    "isStreamingUi": after_ui,
                    "streams": after_st,
                },
            }
        )

    return {
        "check": "stream-ownership",
        "status": "FAIL",
        "file": "web/static/app.js",
        "bounds": {"max_steps": K, "streams": N},
        "extracted": facts,
        "finding": (
            "streamAssistantReply's finally block unconditionally clears activeAbortController "
            "and resets streaming UI without checking ownership. A cancelled stream's late finally "
            "can clobber a newer live stream and allow overlapping requests."
        ),
        "counterexample_trace": trace,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Z3 formal verifier for ViMind")
    parser.add_argument("--check", choices=["all", "sse-termination", "stream-ownership"], default="all")
    args = parser.parse_args()

    results = []
    if args.check in ("all", "sse-termination"):
        results.append(check_sse_termination())
    if args.check in ("all", "stream-ownership"):
        results.append(check_stream_ownership())

    all_pass = all(r["status"] == "PASS" for r in results)
    print(json.dumps({"ok": all_pass, "z3_version": z3.get_version_string(), "results": results}, indent=2, ensure_ascii=False))
    return 0 if all_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
