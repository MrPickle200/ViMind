"""Chat history persistence via Supabase PostgREST or local SQLite fallback."""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx

BackendKind = Literal["mock", "llama", "fallback", "error"]
FeedbackRating = Literal[-1, 1]
FeedbackReason = Literal["incorrect", "unhelpful", "incomplete", "off_topic", "formatting", "other"]
VALID_FEEDBACK_REASONS: tuple[FeedbackReason, ...] = (
    "incorrect",
    "unhelpful",
    "incomplete",
    "off_topic",
    "formatting",
    "other",
)
DEFAULT_SQLITE_PATH = Path(__file__).resolve().parent / "data" / "chat.db"
_PREVIEW_MAX_LEN = 140
_VALID_BACKENDS = {"mock", "llama", "fallback", "error"}
_VALID_FEEDBACK_RATINGS = (-1, 1)
_SQLITE_IN_CHUNK = 500
_SUPABASE_IN_CHUNK = 50


class FeedbackNotFoundError(LookupError):
    """Raised when feedback targets a missing or mismatched assistant message."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _parse_iso_datetime(value: str) -> datetime | None:
    if not value:
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _truncate_preview(text: str, limit: int = _PREVIEW_MAX_LEN) -> str:
    collapsed = " ".join((text or "").split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


def _assistant_timestamp_iso(base_iso: str) -> str:
    dt = _parse_iso_datetime(base_iso) or _utc_now()
    return (dt + timedelta(milliseconds=1)).isoformat()


def _build_daily_series(counts_by_date: dict[str, int], days: int) -> list[dict[str, Any]]:
    today = _utc_now().date()
    return [
        {
            "date": (today - timedelta(days=offset)).isoformat(),
            "turns": counts_by_date.get((today - timedelta(days=offset)).isoformat(), 0),
        }
        for offset in range(days - 1, -1, -1)
    ]


def _empty_summary(backend: str, error: str | None = None) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "backend": backend,
        "configured": True,
        "total_sessions": 0,
        "total_messages": 0,
        "turns_last_24h": 0,
        "by_backend": {},
        "daily": [],
        "recent_turns": [],
    }
    if error:
        summary["error"] = error
    return summary


def _empty_feedback_summary(
    backend: str,
    days: int,
    rating_filter: int | None,
    error: str | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "backend": backend,
        "configured": True,
        "days": days,
        "rating_filter": rating_filter,
        "total": 0,
        "positive": 0,
        "negative": 0,
        "positive_rate": None,
        "by_reason": {},
        "recent_feedback": [],
    }
    if error:
        summary["error"] = error
    return summary


def _normalize_feedback_row(row: dict[str, Any]) -> dict[str, Any]:
    raw_reason = row.get("reason")
    raw_comment = row.get("comment")
    return {
        "message_id": str(row.get("message_id") or ""),
        "session_id": str(row.get("session_id") or ""),
        "model": str(row.get("model") or ""),
        "backend": str(row.get("backend") or ""),
        "rating": int(row["rating"]),
        "reason": str(raw_reason) if raw_reason is not None else None,
        "comment": str(raw_comment) if raw_comment is not None else None,
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
    }


def _compute_feedback_stats(
    rows: list[dict[str, Any]],
) -> tuple[int, int, int, float | None, dict[str, int]]:
    total = len(rows)
    positive = 0
    negative = 0
    by_reason: dict[str, int] = {}
    for row in rows:
        rating = int(row["rating"])
        if rating == 1:
            positive += 1
        elif rating == -1:
            negative += 1
        reason = row.get("reason")
        if reason:
            key = str(reason)
            by_reason[key] = by_reason.get(key, 0) + 1
    positive_rate = round((positive / total) * 100, 1) if total > 0 else None
    return total, positive, negative, positive_rate, by_reason


def _build_user_rows_by_session(rows: list[dict[str, Any]]) -> dict[str, list[tuple[datetime | None, str]]]:
    user_rows_by_session: dict[str, list[tuple[datetime | None, str]]] = {}
    for row in rows:
        if row.get("role") == "user":
            sid = str(row.get("session_id") or "")
            dt = _parse_iso_datetime(str(row.get("created_at") or ""))
            user_rows_by_session.setdefault(sid, []).append((dt, str(row.get("content") or "")))
    return user_rows_by_session


def _pair_user_prompt(
    assistant_row: dict[str, Any],
    session_user_rows: list[tuple[datetime | None, str]],
) -> str:
    """Pick the latest user message content at or before the assistant message timestamp."""
    a_dt = _parse_iso_datetime(str(assistant_row.get("created_at") or ""))
    if a_dt is None:
        return session_user_rows[0][1] if session_user_rows else ""

    best_dt: datetime | None = None
    best_content: str | None = None
    fallback_content: str | None = None
    for u_dt, u_content in session_user_rows:
        if u_dt is None:
            if fallback_content is None:
                fallback_content = u_content
            continue
        if u_dt <= a_dt and (best_dt is None or u_dt > best_dt):
            best_dt = u_dt
            best_content = u_content
    if best_content is not None:
        return best_content
    return fallback_content or ""


def _pair_recent_turns(rows: list[dict[str, Any]], recent_limit: int) -> list[dict[str, Any]]:
    """Pair recent assistant rows (ordered newest first) with their preceding user message."""
    user_rows_by_session = _build_user_rows_by_session(rows)

    turns: list[dict[str, Any]] = []
    for row in rows:
        if row.get("role") != "assistant":
            continue
        sid = str(row.get("session_id") or "")
        user_preview = _truncate_preview(_pair_user_prompt(row, user_rows_by_session.get(sid, [])))
        turns.append(
            {
                "id": str(row.get("id") or ""),
                "session_id": sid,
                "model": str(row.get("model") or ""),
                "backend": str(row.get("backend") or ""),
                "user_preview": user_preview,
                "assistant_preview": _truncate_preview(str(row.get("content") or "")),
                "tokens": row.get("tokens"),
                "latency_ms": row.get("latency_ms"),
                "created_at": str(row.get("created_at") or ""),
            }
        )
        if len(turns) >= recent_limit:
            break
    return turns


def _build_feedback_items(
    feedback_rows: list[dict[str, Any]],
    message_rows: list[dict[str, Any]],
    *,
    include_full_text: bool,
) -> list[dict[str, Any]]:
    user_rows_by_session = _build_user_rows_by_session(message_rows)
    assistant_by_id = {
        str(row.get("id") or ""): row for row in message_rows if row.get("role") == "assistant"
    }
    items: list[dict[str, Any]] = []
    for raw_fb in feedback_rows:
        fb = _normalize_feedback_row(raw_fb)
        assistant_row = assistant_by_id.get(fb["message_id"], {})
        prompt = _pair_user_prompt(assistant_row, user_rows_by_session.get(fb["session_id"], []))
        response = str(assistant_row.get("content") or "")
        if include_full_text:
            items.append(
                {
                    "message_id": fb["message_id"],
                    "session_id": fb["session_id"],
                    "model": fb["model"],
                    "backend": fb["backend"],
                    "prompt": prompt,
                    "response": response,
                    "rating": fb["rating"],
                    "reason": fb["reason"],
                    "comment": fb["comment"],
                    "created_at": fb["created_at"],
                    "updated_at": fb["updated_at"],
                }
            )
        else:
            items.append(
                {
                    **fb,
                    "user_preview": _truncate_preview(prompt),
                    "assistant_preview": _truncate_preview(response),
                }
            )
    return items


def _postgrest_in(values: list[str]) -> str:
    escaped = []
    for val in values:
        safe = val.replace("\\", "\\\\").replace('"', '\\"')
        escaped.append(f'"{safe}"')
    return f"in.({','.join(escaped)})"


@dataclass(frozen=True)
class ChatTurnRecord:
    session_id: str
    model: str
    backend: BackendKind
    user_content: str
    assistant_content: str
    assistant_message_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    tokens: int | None = None
    latency_ms: int | None = None
    tok_per_sec: float | None = None
    fallback_reason: str | None = None
    created_at: str = field(default_factory=_utc_now_iso)


@dataclass(frozen=True)
class MessageFeedbackRecord:
    message_id: str
    session_id: str
    rating: FeedbackRating
    reason: FeedbackReason | None = None
    comment: str | None = None
    updated_at: str = field(default_factory=_utc_now_iso)


class ChatStore(Protocol):
    backend_name: str

    def record_turn(self, record: ChatTurnRecord) -> None: ...

    def summarize(self, days: int = 7, recent_limit: int = 20) -> dict[str, Any]: ...

    def upsert_feedback(self, record: MessageFeedbackRecord) -> dict[str, Any]: ...

    def delete_feedback(self, message_id: str, session_id: str) -> bool: ...

    def summarize_feedback(
        self,
        days: int = 7,
        rating_filter: int | None = None,
        recent_limit: int = 50,
    ) -> dict[str, Any]: ...

    def export_feedback(
        self,
        days: int = 30,
        rating_filter: int | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]: ...


def _parse_content_range_total(header_value: str | None) -> int:
    if not header_value or "/" not in header_value:
        return 0
    total_part = header_value.rsplit("/", 1)[-1].strip()
    try:
        return int(total_part)
    except ValueError:
        return 0


class SupabaseChatStore:
    """ChatStore backed by Supabase PostgREST using the server service_role key."""

    backend_name = "supabase"

    def __init__(self, url: str, service_role_key: str, timeout: float = 5.0) -> None:
        self._base_url = url.strip().rstrip("/")
        self._service_role_key = service_role_key.strip()
        self._timeout = timeout

    def _headers(self, prefer: str | None = None, range_header: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_role_key,
            "Authorization": f"Bearer {self._service_role_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if prefer:
            headers["Prefer"] = prefer
        if range_header:
            headers["Range"] = range_header
        return headers

    def record_turn(self, record: ChatTurnRecord) -> None:
        session_id = record.session_id.strip() or str(uuid.uuid4())
        assistant_message_id = record.assistant_message_id.strip() or str(uuid.uuid4())
        backend = record.backend if record.backend in _VALID_BACKENDS else "error"
        user_ts = record.created_at or _utc_now_iso()
        assistant_ts = _assistant_timestamp_iso(user_ts)

        session_payload = {
            "id": session_id,
            "last_model": record.model,
            "updated_at": assistant_ts,
        }
        messages_payload = [
            {
                "id": str(uuid.uuid4()),
                "session_id": session_id,
                "role": "user",
                "content": record.user_content,
                "model": record.model,
                "backend": backend,
                "tokens": None,
                "latency_ms": None,
                "tok_per_sec": None,
                "fallback_reason": None,
                "created_at": user_ts,
            },
            {
                "id": assistant_message_id,
                "session_id": session_id,
                "role": "assistant",
                "content": record.assistant_content,
                "model": record.model,
                "backend": backend,
                "tokens": record.tokens,
                "latency_ms": record.latency_ms,
                "tok_per_sec": record.tok_per_sec,
                "fallback_reason": record.fallback_reason,
                "created_at": assistant_ts,
            },
        ]

        with httpx.Client(timeout=self._timeout) as client:
            s_resp = client.post(
                f"{self._base_url}/rest/v1/chat_sessions",
                headers=self._headers(prefer="resolution=merge-duplicates,return=minimal"),
                json=session_payload,
            )
            s_resp.raise_for_status()

            m_resp = client.post(
                f"{self._base_url}/rest/v1/chat_messages",
                headers=self._headers(prefer="return=minimal"),
                json=messages_payload,
            )
            m_resp.raise_for_status()

    def _fetch_exact_count(self, client: httpx.Client, table: str) -> int:
        resp = client.get(
            f"{self._base_url}/rest/v1/{table}",
            params={"select": "id"},
            headers=self._headers(prefer="count=exact", range_header="0-0"),
        )
        resp.raise_for_status()
        return _parse_content_range_total(resp.headers.get("content-range"))

    def _fetch_messages_for_sessions(
        self,
        client: httpx.Client,
        session_ids: list[str],
    ) -> list[dict[str, Any]]:
        unique_ids = list(dict.fromkeys(sid for sid in session_ids if sid))
        rows: list[dict[str, Any]] = []
        for idx in range(0, len(unique_ids), _SUPABASE_IN_CHUNK):
            chunk = unique_ids[idx : idx + _SUPABASE_IN_CHUNK]
            resp = client.get(
                f"{self._base_url}/rest/v1/chat_messages",
                params={
                    "select": "id,session_id,role,content,created_at",
                    "session_id": _postgrest_in(chunk),
                    "order": "created_at.desc",
                    "limit": "10000",
                },
                headers=self._headers(),
            )
            resp.raise_for_status()
            payload = resp.json()
            if isinstance(payload, list):
                rows.extend(payload)
        return rows

    def summarize(self, days: int = 7, recent_limit: int = 20) -> dict[str, Any]:
        days = max(1, min(30, days))
        recent_limit = max(1, min(100, recent_limit))
        now = _utc_now()
        cutoff_24h = now - timedelta(hours=24)
        start_date = (now.date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        try:
            with httpx.Client(timeout=self._timeout) as client:
                total_sessions = self._fetch_exact_count(client, "chat_sessions")
                total_messages = self._fetch_exact_count(client, "chat_messages")

                stats_resp = client.get(
                    f"{self._base_url}/rest/v1/chat_messages",
                    params={
                        "select": "backend,created_at",
                        "role": "eq.assistant",
                        "created_at": f"gte.{window_start_iso}",
                        "order": "created_at.desc",
                        "limit": "10000",
                    },
                    headers=self._headers(),
                )
                stats_resp.raise_for_status()
                stats_rows = stats_resp.json()

                recent_resp = client.get(
                    f"{self._base_url}/rest/v1/chat_messages",
                    params={
                        "select": "id,session_id,role,content,model,backend,tokens,latency_ms,created_at",
                        "order": "created_at.desc",
                        "limit": str(max(recent_limit * 4, 40)),
                    },
                    headers=self._headers(),
                )
                recent_resp.raise_for_status()
                recent_rows = recent_resp.json()

                recent_turns = _pair_recent_turns(
                    recent_rows if isinstance(recent_rows, list) else [],
                    recent_limit=recent_limit,
                )
                ratings_by_id: dict[str, int] = {}
                assistant_ids = [turn["id"] for turn in recent_turns if turn.get("id")]
                if assistant_ids:
                    try:
                        fb_resp = client.get(
                            f"{self._base_url}/rest/v1/message_feedback",
                            params={
                                "select": "message_id,rating",
                                "message_id": _postgrest_in(assistant_ids),
                            },
                            headers=self._headers(),
                        )
                        fb_resp.raise_for_status()
                        fb_rows = fb_resp.json()
                        if isinstance(fb_rows, list):
                            for fb_row in fb_rows:
                                mid = str(fb_row.get("message_id") or "")
                                if mid and fb_row.get("rating") in _VALID_FEEDBACK_RATINGS:
                                    ratings_by_id[mid] = int(fb_row["rating"])
                    except (httpx.HTTPError, ValueError):
                        pass
                for turn in recent_turns:
                    turn["rating"] = ratings_by_id.get(turn["id"])
        except (httpx.HTTPError, ValueError) as exc:
            return _empty_summary(self.backend_name, error=f"Supabase query failed ({exc.__class__.__name__})")

        turns_last_24h = 0
        by_backend: dict[str, int] = {}
        daily_counts: dict[str, int] = {}
        for row in stats_rows if isinstance(stats_rows, list) else []:
            backend = str(row.get("backend") or "unknown")
            by_backend[backend] = by_backend.get(backend, 0) + 1
            dt = _parse_iso_datetime(str(row.get("created_at") or ""))
            if dt is not None:
                if dt >= cutoff_24h:
                    turns_last_24h += 1
                day_key = dt.date().isoformat()
                daily_counts[day_key] = daily_counts.get(day_key, 0) + 1

        return {
            "backend": self.backend_name,
            "configured": True,
            "total_sessions": total_sessions,
            "total_messages": total_messages,
            "turns_last_24h": turns_last_24h,
            "by_backend": by_backend,
            "daily": _build_daily_series(daily_counts, days),
            "recent_turns": recent_turns,
        }

    def upsert_feedback(self, record: MessageFeedbackRecord) -> dict[str, Any]:
        message_id = record.message_id.strip()
        session_id = record.session_id.strip()
        updated_at = record.updated_at or _utc_now_iso()

        with httpx.Client(timeout=self._timeout) as client:
            msg_resp = client.get(
                f"{self._base_url}/rest/v1/chat_messages",
                params={
                    "id": f"eq.{message_id}",
                    "session_id": f"eq.{session_id}",
                    "role": "eq.assistant",
                    "select": "id,session_id,model,backend",
                },
                headers=self._headers(),
            )
            msg_resp.raise_for_status()
            msg_rows = msg_resp.json()
            if not isinstance(msg_rows, list) or not msg_rows:
                raise FeedbackNotFoundError(f"Assistant message {message_id} not found for session {session_id}.")
            msg_row = msg_rows[0]

            existing_resp = client.get(
                f"{self._base_url}/rest/v1/message_feedback",
                params={"message_id": f"eq.{message_id}", "select": "message_id"},
                headers=self._headers(),
            )
            existing_resp.raise_for_status()
            existing_rows = existing_resp.json()

            if isinstance(existing_rows, list) and existing_rows:
                save_resp = client.patch(
                    f"{self._base_url}/rest/v1/message_feedback",
                    params={"message_id": f"eq.{message_id}"},
                    headers=self._headers(prefer="return=representation"),
                    json={
                        "rating": int(record.rating),
                        "reason": record.reason,
                        "comment": record.comment,
                        "updated_at": updated_at,
                    },
                )
            else:
                save_resp = client.post(
                    f"{self._base_url}/rest/v1/message_feedback",
                    headers=self._headers(prefer="return=representation"),
                    json={
                        "message_id": message_id,
                        "session_id": session_id,
                        "model": str(msg_row.get("model") or ""),
                        "backend": str(msg_row.get("backend") or "error"),
                        "rating": int(record.rating),
                        "reason": record.reason,
                        "comment": record.comment,
                        "created_at": updated_at,
                        "updated_at": updated_at,
                    },
                )
            save_resp.raise_for_status()
            saved_rows = save_resp.json()
            if not isinstance(saved_rows, list) or not saved_rows:
                raise ValueError("Supabase did not return saved feedback row.")
            return _normalize_feedback_row(saved_rows[0])

    def delete_feedback(self, message_id: str, session_id: str) -> bool:
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.delete(
                f"{self._base_url}/rest/v1/message_feedback",
                params={
                    "message_id": f"eq.{message_id.strip()}",
                    "session_id": f"eq.{session_id.strip()}",
                },
                headers=self._headers(prefer="return=representation"),
            )
            resp.raise_for_status()
            deleted = resp.json()
            return bool(isinstance(deleted, list) and deleted)

    def summarize_feedback(
        self,
        days: int = 7,
        rating_filter: int | None = None,
        recent_limit: int = 50,
    ) -> dict[str, Any]:
        days = max(1, min(30, days))
        recent_limit = max(1, min(100, recent_limit))
        effective_filter = rating_filter if rating_filter in _VALID_FEEDBACK_RATINGS else None
        start_date = (_utc_now().date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        try:
            with httpx.Client(timeout=self._timeout) as client:
                fb_resp = client.get(
                    f"{self._base_url}/rest/v1/message_feedback",
                    params={
                        "select": "message_id,session_id,model,backend,rating,reason,comment,created_at,updated_at",
                        "updated_at": f"gte.{window_start_iso}",
                        "order": "updated_at.desc",
                        "limit": "10000",
                    },
                    headers=self._headers(),
                )
                fb_resp.raise_for_status()
                fb_rows = fb_resp.json()
                all_rows = fb_rows if isinstance(fb_rows, list) else []

                total, positive, negative, positive_rate, by_reason = _compute_feedback_stats(all_rows)
                filtered = [
                    row
                    for row in all_rows
                    if effective_filter is None or int(row["rating"]) == effective_filter
                ][:recent_limit]
                session_ids = [str(row.get("session_id") or "") for row in filtered]
                message_rows = self._fetch_messages_for_sessions(client, session_ids) if session_ids else []
        except (httpx.HTTPError, ValueError) as exc:
            return _empty_feedback_summary(
                self.backend_name,
                days,
                effective_filter,
                error=f"Supabase query failed ({exc.__class__.__name__})",
            )

        return {
            "backend": self.backend_name,
            "configured": True,
            "days": days,
            "rating_filter": effective_filter,
            "total": total,
            "positive": positive,
            "negative": negative,
            "positive_rate": positive_rate,
            "by_reason": by_reason,
            "recent_feedback": _build_feedback_items(filtered, message_rows, include_full_text=False),
        }

    def export_feedback(
        self,
        days: int = 30,
        rating_filter: int | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        days = max(1, min(365, days))
        limit = max(1, min(10000, limit))
        effective_filter = rating_filter if rating_filter in _VALID_FEEDBACK_RATINGS else None
        start_date = (_utc_now().date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        params: dict[str, str] = {
            "select": "message_id,session_id,model,backend,rating,reason,comment,created_at,updated_at",
            "updated_at": f"gte.{window_start_iso}",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if effective_filter is not None:
            params["rating"] = f"eq.{effective_filter}"

        with httpx.Client(timeout=self._timeout) as client:
            fb_resp = client.get(
                f"{self._base_url}/rest/v1/message_feedback",
                params=params,
                headers=self._headers(),
            )
            fb_resp.raise_for_status()
            fb_rows = fb_resp.json()
            rows = fb_rows if isinstance(fb_rows, list) else []
            session_ids = [str(row.get("session_id") or "") for row in rows]
            message_rows = self._fetch_messages_for_sessions(client, session_ids) if session_ids else []

        return _build_feedback_items(rows, message_rows, include_full_text=True)


class LocalSqliteChatStore:
    """ChatStore backed by a local SQLite database file (WAL mode)."""

    backend_name = "sqlite"

    def __init__(self, db_path: Path = DEFAULT_SQLITE_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_schema(self) -> None:
        with self._write_lock, closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                create table if not exists chat_sessions (
                    id text primary key,
                    created_at text not null,
                    updated_at text not null,
                    last_model text not null default 'vimind-176m'
                );

                create table if not exists chat_messages (
                    id text primary key,
                    session_id text not null references chat_sessions(id) on delete cascade,
                    role text not null check (role in ('user', 'assistant')),
                    content text not null,
                    model text not null,
                    backend text not null check (backend in ('mock', 'llama', 'fallback', 'error')),
                    tokens integer,
                    latency_ms integer,
                    tok_per_sec real,
                    fallback_reason text,
                    created_at text not null
                );

                create index if not exists idx_chat_messages_session_created_at
                    on chat_messages (session_id, created_at desc);

                create index if not exists idx_chat_messages_created_at
                    on chat_messages (created_at desc);

                create table if not exists message_feedback (
                    message_id text primary key references chat_messages(id) on delete cascade,
                    session_id text not null,
                    rating integer not null check (rating in (-1, 1)),
                    reason text check (reason is null or reason in ('incorrect', 'unhelpful', 'incomplete', 'off_topic', 'formatting', 'other')),
                    comment text,
                    model text not null,
                    backend text not null check (backend in ('mock', 'llama', 'fallback', 'error')),
                    created_at text not null,
                    updated_at text not null
                );

                create index if not exists idx_message_feedback_updated_at
                    on message_feedback (updated_at desc);

                create index if not exists idx_message_feedback_rating_updated_at
                    on message_feedback (rating, updated_at desc);

                create index if not exists idx_message_feedback_session_id
                    on message_feedback (session_id);
                """
            )

    def _fetch_messages_for_sessions(
        self,
        conn: sqlite3.Connection,
        session_ids: list[str],
    ) -> list[dict[str, Any]]:
        unique_ids = list(dict.fromkeys(sid for sid in session_ids if sid))
        rows: list[dict[str, Any]] = []
        for idx in range(0, len(unique_ids), _SQLITE_IN_CHUNK):
            chunk = unique_ids[idx : idx + _SQLITE_IN_CHUNK]
            placeholders = ",".join("?" for _ in chunk)
            fetched = conn.execute(
                f"""
                select id, session_id, role, content, created_at
                from chat_messages
                where session_id in ({placeholders})
                order by created_at desc
                """,
                chunk,
            ).fetchall()
            rows.extend(dict(r) for r in fetched)
        return rows

    def record_turn(self, record: ChatTurnRecord) -> None:
        session_id = record.session_id.strip() or str(uuid.uuid4())
        assistant_message_id = record.assistant_message_id.strip() or str(uuid.uuid4())
        backend = record.backend if record.backend in _VALID_BACKENDS else "error"
        user_ts = record.created_at or _utc_now_iso()
        assistant_ts = _assistant_timestamp_iso(user_ts)

        with self._write_lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """
                insert into chat_sessions (id, created_at, updated_at, last_model)
                values (?, ?, ?, ?)
                on conflict(id) do update set
                    updated_at = excluded.updated_at,
                    last_model = excluded.last_model
                """,
                (session_id, user_ts, assistant_ts, record.model),
            )
            conn.executemany(
                """
                insert into chat_messages (
                    id, session_id, role, content, model, backend,
                    tokens, latency_ms, tok_per_sec, fallback_reason, created_at
                )
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(uuid.uuid4()),
                        session_id,
                        "user",
                        record.user_content,
                        record.model,
                        backend,
                        None,
                        None,
                        None,
                        None,
                        user_ts,
                    ),
                    (
                        assistant_message_id,
                        session_id,
                        "assistant",
                        record.assistant_content,
                        record.model,
                        backend,
                        record.tokens,
                        record.latency_ms,
                        record.tok_per_sec,
                        record.fallback_reason,
                        assistant_ts,
                    ),
                ],
            )

    def summarize(self, days: int = 7, recent_limit: int = 20) -> dict[str, Any]:
        days = max(1, min(30, days))
        recent_limit = max(1, min(100, recent_limit))
        now = _utc_now()
        cutoff_24h = now - timedelta(hours=24)
        start_date = (now.date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        try:
            with closing(self._connect()) as conn:
                total_sessions = int(conn.execute("select count(*) from chat_sessions").fetchone()[0])
                total_messages = int(conn.execute("select count(*) from chat_messages").fetchone()[0])
                stats_rows = conn.execute(
                    """
                    select backend, created_at
                    from chat_messages
                    where role = 'assistant' and created_at >= ?
                    order by created_at desc
                    """,
                    (window_start_iso,),
                ).fetchall()
                recent_rows = conn.execute(
                    """
                    select id, session_id, role, content, model, backend, tokens, latency_ms, created_at
                    from chat_messages
                    order by created_at desc
                    limit ?
                    """,
                    (max(recent_limit * 4, 40),),
                ).fetchall()
                recent_turns = _pair_recent_turns([dict(r) for r in recent_rows], recent_limit=recent_limit)
                assistant_ids = [turn["id"] for turn in recent_turns if turn.get("id")]
                ratings_by_id: dict[str, int] = {}
                if assistant_ids:
                    placeholders = ",".join("?" for _ in assistant_ids)
                    fb_rows = conn.execute(
                        f"select message_id, rating from message_feedback where message_id in ({placeholders})",
                        assistant_ids,
                    ).fetchall()
                    ratings_by_id = {str(r["message_id"]): int(r["rating"]) for r in fb_rows}
                for turn in recent_turns:
                    turn["rating"] = ratings_by_id.get(turn["id"])
        except sqlite3.Error as exc:
            return _empty_summary(self.backend_name, error=f"SQLite query failed ({exc.__class__.__name__})")

        turns_last_24h = 0
        by_backend: dict[str, int] = {}
        daily_counts: dict[str, int] = {}
        for row in stats_rows:
            backend = str(row["backend"] or "unknown")
            by_backend[backend] = by_backend.get(backend, 0) + 1
            dt = _parse_iso_datetime(str(row["created_at"] or ""))
            if dt is not None:
                if dt >= cutoff_24h:
                    turns_last_24h += 1
                day_key = dt.date().isoformat()
                daily_counts[day_key] = daily_counts.get(day_key, 0) + 1

        return {
            "backend": self.backend_name,
            "configured": True,
            "total_sessions": total_sessions,
            "total_messages": total_messages,
            "turns_last_24h": turns_last_24h,
            "by_backend": by_backend,
            "daily": _build_daily_series(daily_counts, days),
            "recent_turns": recent_turns,
        }

    def upsert_feedback(self, record: MessageFeedbackRecord) -> dict[str, Any]:
        message_id = record.message_id.strip()
        session_id = record.session_id.strip()
        updated_at = record.updated_at or _utc_now_iso()

        with self._write_lock, closing(self._connect()) as conn, conn:
            msg_row = conn.execute(
                """
                select id, session_id, model, backend
                from chat_messages
                where id = ? and session_id = ? and role = 'assistant'
                """,
                (message_id, session_id),
            ).fetchone()
            if msg_row is None:
                raise FeedbackNotFoundError(f"Assistant message {message_id} not found for session {session_id}.")

            conn.execute(
                """
                insert into message_feedback (
                    message_id, session_id, rating, reason, comment,
                    model, backend, created_at, updated_at
                )
                values (?, ?, ?, ?, ?, ?, ?, ?, ?)
                on conflict(message_id) do update set
                    rating = excluded.rating,
                    reason = excluded.reason,
                    comment = excluded.comment,
                    updated_at = excluded.updated_at
                """,
                (
                    message_id,
                    session_id,
                    int(record.rating),
                    record.reason,
                    record.comment,
                    str(msg_row["model"]),
                    str(msg_row["backend"]),
                    updated_at,
                    updated_at,
                ),
            )
            saved = conn.execute(
                """
                select message_id, session_id, model, backend, rating, reason, comment, created_at, updated_at
                from message_feedback
                where message_id = ?
                """,
                (message_id,),
            ).fetchone()
            return _normalize_feedback_row(dict(saved))

    def delete_feedback(self, message_id: str, session_id: str) -> bool:
        with self._write_lock, closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "delete from message_feedback where message_id = ? and session_id = ?",
                (message_id.strip(), session_id.strip()),
            )
            return cursor.rowcount > 0

    def summarize_feedback(
        self,
        days: int = 7,
        rating_filter: int | None = None,
        recent_limit: int = 50,
    ) -> dict[str, Any]:
        days = max(1, min(30, days))
        recent_limit = max(1, min(100, recent_limit))
        effective_filter = rating_filter if rating_filter in _VALID_FEEDBACK_RATINGS else None
        start_date = (_utc_now().date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        try:
            with closing(self._connect()) as conn:
                all_raw = conn.execute(
                    """
                    select message_id, session_id, model, backend, rating, reason, comment, created_at, updated_at
                    from message_feedback
                    where updated_at >= ?
                    order by updated_at desc
                    """,
                    (window_start_iso,),
                ).fetchall()
                all_rows = [dict(r) for r in all_raw]
                total, positive, negative, positive_rate, by_reason = _compute_feedback_stats(all_rows)
                filtered = [
                    row
                    for row in all_rows
                    if effective_filter is None or int(row["rating"]) == effective_filter
                ][:recent_limit]
                session_ids = [str(row.get("session_id") or "") for row in filtered]
                message_rows = self._fetch_messages_for_sessions(conn, session_ids) if session_ids else []
        except sqlite3.Error as exc:
            return _empty_feedback_summary(
                self.backend_name,
                days,
                effective_filter,
                error=f"SQLite query failed ({exc.__class__.__name__})",
            )

        return {
            "backend": self.backend_name,
            "configured": True,
            "days": days,
            "rating_filter": effective_filter,
            "total": total,
            "positive": positive,
            "negative": negative,
            "positive_rate": positive_rate,
            "by_reason": by_reason,
            "recent_feedback": _build_feedback_items(filtered, message_rows, include_full_text=False),
        }

    def export_feedback(
        self,
        days: int = 30,
        rating_filter: int | None = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        days = max(1, min(365, days))
        limit = max(1, min(10000, limit))
        effective_filter = rating_filter if rating_filter in _VALID_FEEDBACK_RATINGS else None
        start_date = (_utc_now().date() - timedelta(days=days - 1)).isoformat()
        window_start_iso = f"{start_date}T00:00:00+00:00"

        params: list[Any] = [window_start_iso]
        rating_clause = ""
        if effective_filter is not None:
            rating_clause = "and rating = ?"
            params.append(effective_filter)
        params.append(limit)

        with closing(self._connect()) as conn:
            raw_rows = conn.execute(
                f"""
                select message_id, session_id, model, backend, rating, reason, comment, created_at, updated_at
                from message_feedback
                where updated_at >= ? {rating_clause}
                order by updated_at desc
                limit ?
                """,
                params,
            ).fetchall()
            rows = [dict(r) for r in raw_rows]
            session_ids = [str(row.get("session_id") or "") for row in rows]
            message_rows = self._fetch_messages_for_sessions(conn, session_ids) if session_ids else []

        return _build_feedback_items(rows, message_rows, include_full_text=True)


def create_chat_store() -> ChatStore:
    """Create a SupabaseChatStore when configured, otherwise fall back to local SQLite."""
    url = os.getenv("SUPABASE_URL", "").strip()
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if url and service_role_key:
        return SupabaseChatStore(url=url, service_role_key=service_role_key)
    return LocalSqliteChatStore(db_path=DEFAULT_SQLITE_PATH)
