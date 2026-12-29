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
DEFAULT_SQLITE_PATH = Path(__file__).resolve().parent / "data" / "chat.db"
_PREVIEW_MAX_LEN = 140
_VALID_BACKENDS = {"mock", "llama", "fallback", "error"}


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


def _pair_recent_turns(rows: list[dict[str, Any]], recent_limit: int) -> list[dict[str, Any]]:
    """Pair recent assistant rows (ordered newest first) with their preceding user message."""
    user_rows_by_session: dict[str, list[tuple[datetime | None, str]]] = {}
    for row in rows:
        if row.get("role") == "user":
            sid = str(row.get("session_id") or "")
            dt = _parse_iso_datetime(str(row.get("created_at") or ""))
            user_rows_by_session.setdefault(sid, []).append((dt, str(row.get("content") or "")))

    turns: list[dict[str, Any]] = []
    for row in rows:
        if row.get("role") != "assistant":
            continue
        sid = str(row.get("session_id") or "")
        a_dt = _parse_iso_datetime(str(row.get("created_at") or ""))
        user_preview = ""
        for u_dt, u_content in user_rows_by_session.get(sid, []):
            if a_dt is None or u_dt is None or u_dt <= a_dt:
                user_preview = _truncate_preview(u_content)
                break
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


@dataclass(frozen=True)
class ChatTurnRecord:
    session_id: str
    model: str
    backend: BackendKind
    user_content: str
    assistant_content: str
    tokens: int | None = None
    latency_ms: int | None = None
    tok_per_sec: float | None = None
    fallback_reason: str | None = None
    created_at: str = field(default_factory=_utc_now_iso)


class ChatStore(Protocol):
    backend_name: str

    def record_turn(self, record: ChatTurnRecord) -> None: ...

    def summarize(self, days: int = 7, recent_limit: int = 20) -> dict[str, Any]: ...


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

        recent_turns = _pair_recent_turns(
            recent_rows if isinstance(recent_rows, list) else [],
            recent_limit=recent_limit,
        )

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
                """
            )

    def record_turn(self, record: ChatTurnRecord) -> None:
        session_id = record.session_id.strip() or str(uuid.uuid4())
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
                        str(uuid.uuid4()),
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

        recent_turns = _pair_recent_turns([dict(r) for r in recent_rows], recent_limit=recent_limit)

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


def create_chat_store() -> ChatStore:
    """Create a SupabaseChatStore when configured, otherwise fall back to local SQLite."""
    url = os.getenv("SUPABASE_URL", "").strip()
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if url and service_role_key:
        return SupabaseChatStore(url=url, service_role_key=service_role_key)
    return LocalSqliteChatStore(db_path=DEFAULT_SQLITE_PATH)
