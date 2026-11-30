begin;
alter table public.user_preferences
    add column topics text[] not null default '{}' check (cardinality(topics) <= 12 and length(array_to_string(topics,',')) <= 500),
    add column companies text[] not null default '{}' check (cardinality(companies) <= 12 and length(array_to_string(companies,',')) <= 500),
    add column news_alerts boolean not null default false;

create table public.news_alerts (
    user_id uuid not null references auth.users(id) on delete cascade,
    article_id text not null references public.articles(id) on delete cascade,
    matched_term text not null,
    created_at timestamptz not null default now(),
    read_at timestamptz,
    primary key(user_id, article_id)
);
create index monitoring_opt_in on public.user_preferences(user_id) where news_alerts;
create index articles_monitoring_recency on public.articles((coalesce(published_at, collected_at)) desc, id);
create index news_alerts_latest on public.news_alerts(user_id, created_at desc, article_id);
create index news_alerts_article on public.news_alerts(article_id);
alter table public.news_alerts enable row level security;
revoke all on public.news_alerts from public, anon, authenticated;
grant select, update(read_at), delete on public.news_alerts to authenticated;
create policy alerts_owner on public.news_alerts for all to authenticated
    using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);

create function public.monitoring_match(corpus text, term text) returns boolean
language sql immutable strict set search_path = '' as $$
    select length(trim(term)) between 2 and 48
        and strpos(' ' || regexp_replace(lower(corpus), '[^[:alnum:]]+', ' ', 'g') || ' ',
                   ' ' || regexp_replace(lower(trim(term)), '[^[:alnum:]]+', ' ', 'g') || ' ') > 0
        and term ~ '[[:alnum:]]'
$$;

create function public.notify_followers() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
    if tg_op = 'UPDATE' and (old.title, old.description) is not distinct from (new.title, new.description) then
        return new;
    end if;
    if tg_op = 'INSERT' and coalesce(new.published_at, new.collected_at) < now() - interval '7 days' then
        return new;
    end if;
    insert into public.news_alerts(user_id, article_id, matched_term)
    select p.user_id, new.id, match.term
    from public.user_preferences p
    cross join lateral (
        select term from unnest(p.topics || p.companies) term
        where public.monitoring_match(new.title || ' ' || new.description || ' ' || new.source, term)
        limit 1
    ) match
    where p.news_alerts
    on conflict(user_id, article_id) do nothing;
    return new;
end;
$$;
revoke execute on function public.notify_followers() from public, anon, authenticated;
create trigger notify_news_followers after insert or update on public.articles
for each row execute function public.notify_followers();

create function public.personalized_news() returns jsonb
language sql stable security invoker set search_path = '' as $$
    with matches as (
        select a.*, (
            select count(distinct lower(trim(term))) from unnest(p.topics || p.companies) term
            where public.monitoring_match(a.title || ' ' || a.description || ' ' || a.source, term)
        ) as matches
        from public.articles a
        cross join public.user_preferences p
        where p.user_id = (select auth.uid()) and coalesce(a.published_at, a.collected_at) >= now() - interval '30 days'
          and cardinality(p.topics || p.companies) > 0
    ), ranked as (
        select * from matches where matches > 0
        order by matches desc, coalesce(published_at, collected_at) desc, id limit 30
    )
    select coalesce(jsonb_agg(to_jsonb(ranked) - 'title_key' - 'search_document' - 'source_id'
       - 'canonical_url' - 'content_revision' - 'matches'
       order by matches desc, coalesce(published_at, collected_at) desc, id), '[]'::jsonb) from ranked;
$$;
revoke execute on function public.personalized_news() from public, anon, authenticated;
grant execute on function public.personalized_news() to authenticated;
commit;

