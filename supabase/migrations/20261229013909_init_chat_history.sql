-- ViMind chat history schema (server-side access via service_role key only).

create table if not exists public.chat_sessions (
    id text primary key,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    last_model text not null default 'vimind-176m'
);

create table if not exists public.chat_messages (
    id uuid primary key default gen_random_uuid(),
    session_id text not null references public.chat_sessions(id) on delete cascade,
    role text not null check (role in ('user', 'assistant')),
    content text not null,
    model text not null,
    backend text not null check (backend in ('mock', 'llama', 'fallback', 'error')),
    tokens integer,
    latency_ms integer,
    tok_per_sec double precision,
    fallback_reason text,
    created_at timestamptz not null default now()
);

create index if not exists idx_chat_messages_session_created_at
    on public.chat_messages (session_id, created_at desc);

create index if not exists idx_chat_messages_created_at
    on public.chat_messages (created_at desc);

alter table public.chat_sessions enable row level security;
alter table public.chat_messages enable row level security;
