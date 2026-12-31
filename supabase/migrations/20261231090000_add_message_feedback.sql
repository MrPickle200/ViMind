-- ViMind RLHF message feedback schema (server-side access via service_role key only).

create table if not exists public.message_feedback (
    message_id uuid primary key references public.chat_messages(id) on delete cascade,
    session_id text not null,
    rating smallint not null check (rating in (-1, 1)),
    reason text check (reason is null or reason in ('incorrect', 'unhelpful', 'incomplete', 'off_topic', 'formatting', 'other')),
    comment text,
    model text not null,
    backend text not null check (backend in ('mock', 'llama', 'fallback', 'error')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_message_feedback_updated_at
    on public.message_feedback (updated_at desc);

create index if not exists idx_message_feedback_rating_updated_at
    on public.message_feedback (rating, updated_at desc);

create index if not exists idx_message_feedback_session_id
    on public.message_feedback (session_id);

alter table public.message_feedback enable row level security;
