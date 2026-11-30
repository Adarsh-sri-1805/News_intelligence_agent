begin;

create table public.news_sources (
    id text primary key,
    name text not null,
    feed_url text not null,
    website_url text not null,
    category text not null check (category in ('ai-technology', 'ai-security')),
    state text not null check (state in ('pending', 'ok', 'error')),
    checked_at timestamptz,
    article_count integer not null default 0 check (article_count >= 0),
    error text
);

create table public.articles (
    id text primary key check (id ~ '^[0-9a-f]{32}$'),
    source_id text not null references public.news_sources(id),
    source text not null,
    title text not null,
    description text not null default '',
    original_url text not null,
    canonical_url text not null,
    image_url text,
    published_at timestamptz,
    category text not null check (category in ('ai-technology', 'ai-security')),
    collected_at timestamptz not null,
    title_key text generated always as (trim(regexp_replace(lower(title), '[^[:alnum:]]+', ' ', 'g'))) stored unique,
    search_document tsvector generated always as (
        to_tsvector('simple', title || ' ' || description || ' ' || source)
    ) stored
);

create index articles_newest on public.articles (published_at desc nulls last, id desc);
create unique index articles_canonical on public.articles (md5(canonical_url));
create index articles_oldest on public.articles (published_at asc nulls last, id asc);
create index articles_category_newest on public.articles (category, published_at desc nulls last, id desc);
create index articles_search on public.articles using gin (search_document);
create index articles_source on public.articles (source_id);

create table public.article_analysis (
    article_id text primary key references public.articles(id) on delete cascade,
    summary text,
    tags text[] not null default '{}',
    metadata jsonb not null default '{}',
    updated_at timestamptz not null default now()
);

create table public.profiles (
    user_id uuid primary key references auth.users(id) on delete cascade,
    display_name text not null default '' check (char_length(display_name) <= 80)
);

create table public.bookmarks (
    user_id uuid not null references auth.users(id) on delete cascade,
    article_id text not null references public.articles(id) on delete cascade,
    created_at timestamptz not null default now(),
    primary key (user_id, article_id)
);

create table public.reading_history (
    user_id uuid not null references auth.users(id) on delete cascade,
    article_id text not null references public.articles(id) on delete cascade,
    read_at timestamptz not null default now(),
    primary key (user_id, article_id)
);

create index bookmarks_recent on public.bookmarks (user_id, created_at desc, article_id);
create index bookmarks_article on public.bookmarks (article_id);
create index reading_history_recent on public.reading_history (user_id, read_at desc, article_id);
create index reading_history_article on public.reading_history (article_id);

create table public.user_preferences (
    user_id uuid primary key references auth.users(id) on delete cascade,
    track_reading_history boolean not null default true
);

create table public.api_usage (
    id bigint generated always as identity primary key,
    provider text not null,
    operation text not null,
    succeeded boolean not null,
    units integer not null default 1 check (units >= 0),
    occurred_at timestamptz not null default now()
);

create index api_usage_by_provider on public.api_usage (provider, occurred_at desc);

create table public.collection_runs (
    id bigint generated always as identity primary key,
    started_at timestamptz not null,
    finished_at timestamptz not null check (finished_at >= started_at),
    trigger text not null check (trigger in ('automatic', 'manual')),
    source_results jsonb not null,
    inserted_count integer not null check (inserted_count >= 0)
);

create index collection_runs_recent on public.collection_runs (finished_at desc);
create index collection_runs_manual on public.collection_runs (finished_at desc) where trigger = 'manual';

alter table public.articles enable row level security;
alter table public.news_sources enable row level security;
alter table public.article_analysis enable row level security;
alter table public.profiles enable row level security;
alter table public.bookmarks enable row level security;
alter table public.reading_history enable row level security;
alter table public.user_preferences enable row level security;
alter table public.api_usage enable row level security;
alter table public.collection_runs enable row level security;

revoke all on public.articles, public.news_sources, public.article_analysis, public.profiles,
    public.bookmarks, public.reading_history, public.user_preferences, public.api_usage,
    public.collection_runs from public, anon, authenticated;

grant select on public.articles, public.news_sources to anon, authenticated;
grant select, insert, update on public.profiles, public.user_preferences to authenticated;
grant select, insert, delete on public.bookmarks to authenticated;
grant select, delete on public.reading_history to authenticated;
grant select, insert, update, delete on public.articles, public.news_sources,
    public.article_analysis, public.profiles, public.bookmarks, public.reading_history,
    public.user_preferences, public.api_usage, public.collection_runs to service_role;
grant usage, select on sequence public.api_usage_id_seq, public.collection_runs_id_seq to service_role;

create policy public_articles on public.articles for select to anon, authenticated using (true);
create policy public_sources on public.news_sources for select to anon, authenticated using (true);
create policy own_profile on public.profiles for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy own_preferences on public.user_preferences for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy own_bookmarks on public.bookmarks for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy own_history on public.reading_history for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);

create function public.record_article_read(article text)
returns void language plpgsql security definer set search_path = '' as $$
declare
    reader uuid := auth.uid();
begin
    if reader is null then
        raise insufficient_privilege;
    end if;
    if coalesce((select track_reading_history from public.user_preferences where user_id = reader), true) then
        insert into public.reading_history (user_id, article_id)
        values (reader, article)
        on conflict (user_id, article_id) do update set read_at = now();
    end if;
end;
$$;

revoke execute on function public.record_article_read(text) from public, anon, authenticated;
grant execute on function public.record_article_read(text) to authenticated;

create function public.save_account_settings(name text, track_history boolean)
returns void language plpgsql security invoker set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
begin
    insert into public.profiles (user_id, display_name) values (owner_id, name)
    on conflict (user_id) do update set display_name = excluded.display_name;

    insert into public.user_preferences (user_id, track_reading_history) values (owner_id, track_history)
    on conflict (user_id) do update set track_reading_history = excluded.track_reading_history;
end;
$$;

revoke execute on function public.save_account_settings(text, boolean) from public, anon, authenticated;
grant execute on function public.save_account_settings(text, boolean) to authenticated;

create function public.store_collection(
    sources jsonb, articles jsonb, started timestamptz, finished timestamptz, manual boolean
)
returns integer language plpgsql security invoker set search_path = '' as $$
declare
    inserted integer;
begin
    insert into public.news_sources (id, name, feed_url, website_url, category, state, checked_at, article_count, error)
    select id, name, feed_url, website_url, category, state, checked_at, article_count, error
    from jsonb_populate_recordset(null::public.news_sources, sources)
    order by id
    on conflict (id) do update set
        name = excluded.name, feed_url = excluded.feed_url, website_url = excluded.website_url,
        category = excluded.category, state = excluded.state, checked_at = excluded.checked_at,
        article_count = excluded.article_count, error = excluded.error
    where public.news_sources.checked_at is null or excluded.checked_at >= public.news_sources.checked_at;

    insert into public.articles (
        id, source_id, source, title, description, original_url, canonical_url,
        image_url, published_at, category, collected_at
    )
    select id, source_id, source, title, description, original_url, canonical_url,
        image_url, published_at, category, collected_at
    from jsonb_populate_recordset(null::public.articles, articles)
    order by id
    on conflict do nothing;
    get diagnostics inserted = row_count;

    insert into public.collection_runs (started_at, finished_at, trigger, source_results, inserted_count)
    values (started, finished, case when manual then 'manual' else 'automatic' end, sources, inserted);

    insert into public.api_usage (provider, operation, succeeded, occurred_at)
    select id, 'rss_fetch', state = 'ok', checked_at
    from jsonb_populate_recordset(null::public.news_sources, sources);

    return inserted;
end;
$$;

revoke execute on function public.store_collection(jsonb, jsonb, timestamptz, timestamptz, boolean)
    from public, anon, authenticated;
grant execute on function public.store_collection(jsonb, jsonb, timestamptz, timestamptz, boolean)
    to service_role;

create function public.list_news_articles(topic text, query text, oldest boolean, page_number bigint, page_size integer)
returns jsonb language sql stable security invoker set search_path = '' as $$
    select jsonb_build_object(
        'total', (
            select count(*) from public.articles a
            where (topic is null or a.category = topic)
            and (btrim(query) = '' or a.search_document @@ plainto_tsquery('simple', query))
        ),
        'items', coalesce((
            select jsonb_agg(to_jsonb(row) - 'canonical_url' - 'search_document' - 'title_key' - 'source_id'
                order by
                    case when oldest then row.published_at end asc nulls last,
                    case when not oldest then row.published_at end desc nulls last,
                    case when oldest then row.id end asc,
                    case when not oldest then row.id end desc)
            from (
                select a.* from public.articles a
                where (topic is null or a.category = topic)
                and (btrim(query) = '' or a.search_document @@ plainto_tsquery('simple', query))
                order by
                    case when oldest then a.published_at end asc nulls last,
                    case when not oldest then a.published_at end desc nulls last,
                    case when oldest then a.id end asc,
                    case when not oldest then a.id end desc
                limit page_size offset ((page_number - 1) * page_size)
            ) row
        ), '[]'::jsonb)
    );
$$;

revoke execute on function public.list_news_articles(text, text, boolean, bigint, integer)
    from public, anon, authenticated;
grant execute on function public.list_news_articles(text, text, boolean, bigint, integer) to service_role;

commit;

