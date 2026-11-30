begin;
create table public.assistant_turns (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    thread_id uuid not null,
    question text not null check (length(question) between 1 and 800),
    article_ids text[] not null default '{}' check (cardinality(article_ids) <= 4),
    answer text not null check (length(answer) between 1 and 3000),
    citations jsonb not null default '[]',
    generated boolean not null default false,
    created_at timestamptz not null default now()
);
create index assistant_turns_owner_thread on public.assistant_turns(user_id, thread_id, created_at desc, id);
alter table public.assistant_turns enable row level security;
revoke all on public.assistant_turns from public, anon, authenticated;
grant select, insert, delete on public.assistant_turns to authenticated;
create policy assistant_owner on public.assistant_turns for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
commit;

