begin;

alter table public.articles add column content_revision timestamptz;
update public.articles set content_revision = collected_at;
alter table public.articles alter column content_revision set default clock_timestamp(),
    alter column content_revision set not null;
create index articles_analysis_revision on public.articles (content_revision desc);

alter table public.article_analysis
    add column article_revision timestamptz,
    add column status text not null default 'processing'
        check (status in ('pending', 'processing', 'retrying', 'summarized', 'analyzed', 'failed')),
    add column summary_attempts integer not null default 0,
    add column insight_attempts integer not null default 0,
    add column next_attempt_at timestamptz;

update public.article_analysis x set article_revision = a.content_revision,
    status = case when nullif(btrim(x.summary), '') is null then 'processing' else 'summarized' end,
    summary = nullif(btrim(x.summary), '')
from public.articles a where a.id = x.article_id;
alter table public.article_analysis alter column article_revision set not null;

create table public.analysis_pipeline_control (
    singleton boolean primary key default true check (singleton),
    activated_at timestamptz not null,
    lease_id uuid,
    lease_until timestamptz
);

create table public.analysis_job_runs (
    id uuid primary key,
    started_at timestamptz not null default clock_timestamp(),
    finished_at timestamptz,
    status text not null check (status in ('running', 'completed', 'deferred', 'failed', 'interrupted')),
    article_slots integer not null default 0,
    summarized integer not null default 0,
    analyzed integer not null default 0,
    deferred integer not null default 0,
    failed integer not null default 0
);

create table public.analysis_article_budget (
    quota_day date primary key,
    used integer not null default 0 check (used >= 0)
);

create index analysis_job_runs_started on public.analysis_job_runs (started_at desc);
alter table public.analysis_pipeline_control enable row level security;
alter table public.analysis_job_runs enable row level security;
alter table public.analysis_article_budget enable row level security;
revoke all on public.analysis_pipeline_control, public.analysis_job_runs, public.analysis_article_budget from public, anon, authenticated;
grant select, insert, update on public.analysis_pipeline_control, public.analysis_job_runs, public.analysis_article_budget to service_role;

-- RSS inserts are still deduplicated by the original unique constraints. For an
-- existing canonical ID, ingest changed evidence without changing its identity.
create function public.ingest_article_revision() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
    if tg_op = 'UPDATE' then
        if (old.title, old.description, old.source) is distinct from (new.title, new.description, new.source) then
            new.content_revision := clock_timestamp();
        end if;
        return new;
    end if;

    update public.articles a set
        title = new.title,
        description = coalesce(nullif(new.description, ''), a.description),
        source = new.source,
        original_url = new.original_url,
        image_url = coalesce(new.image_url, a.image_url),
        published_at = coalesce(new.published_at, a.published_at),
        category = new.category
    where a.id = new.id and a.source_id = new.source_id
        and new.collected_at >= greatest(a.collected_at, a.content_revision)
        and not exists (
            select from public.articles other where other.id <> a.id
            and other.title_key = trim(regexp_replace(lower(new.title), '[^[:alnum:]]+', ' ', 'g'))
        )
        and (a.title, a.description, a.source, a.original_url, a.image_url, a.published_at, a.category)
            is distinct from (new.title, coalesce(nullif(new.description, ''), a.description), new.source, new.original_url,
                coalesce(new.image_url, a.image_url), coalesce(new.published_at, a.published_at), new.category);
    new.content_revision := new.collected_at;
    return new;
end;
$$;

create trigger ingest_article_revision before insert or update on public.articles
for each row execute function public.ingest_article_revision();
revoke execute on function public.ingest_article_revision() from public, anon, authenticated;

-- A durable lease covers both scheduled collection and analysis.
create function public.begin_analysis_run(run_id uuid, lease_seconds integer, activate boolean) returns boolean
language plpgsql security invoker set search_path = '' as $$
declare
    previous_id uuid;
    previous_until timestamptz;
begin
    insert into public.analysis_pipeline_control(activated_at) values ('infinity') on conflict do nothing;
    select lease_id, lease_until into previous_id, previous_until
    from public.analysis_pipeline_control where singleton for update;
    if previous_until > clock_timestamp() then
        return false;
    end if;
    if previous_id is not null then
        update public.analysis_job_runs set status = 'interrupted', finished_at = clock_timestamp()
        where id = previous_id and status = 'running';
    end if;
    update public.analysis_pipeline_control set lease_id = run_id,
        lease_until = clock_timestamp() + make_interval(secs => lease_seconds),
        activated_at = case when activate and activated_at = 'infinity' then clock_timestamp() else activated_at end
    where singleton;
    insert into public.analysis_job_runs(id, status) values (run_id, 'running');
    return true;
end;
$$;

create function public.finish_analysis_run(run_id uuid, outcome text, summary_count integer,
    insight_count integer, deferred_count integer, failed_count integer) returns void
language plpgsql security invoker set search_path = '' as $$
begin
    update public.analysis_pipeline_control set lease_id = null, lease_until = null
    where singleton and lease_id = run_id;
    if found then
        update public.analysis_job_runs set finished_at = clock_timestamp(), status = outcome,
            summarized = summary_count, analyzed = insight_count, deferred = deferred_count, failed = failed_count
        where id = run_id;
    end if;
end;
$$;

create function public.analysis_candidates(run_id uuid, stage text, batch_size integer, daily_articles integer,
    recent_days integer, importance_threshold integer, max_attempts integer) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare
    activation timestamptz;
    allowed integer := batch_size;
    selected jsonb;
    today date := (clock_timestamp() at time zone 'UTC')::date;
begin
    select activated_at into activation from public.analysis_pipeline_control
    where singleton and lease_id = run_id and lease_until > clock_timestamp() for update;
    if not found then
        return '[]'::jsonb;
    end if;
    if stage = 'summary' then
        insert into public.analysis_article_budget(quota_day) values (today) on conflict do nothing;
        select least(allowed, greatest(0, daily_articles - used)) into allowed
        from public.analysis_article_budget where quota_day = today;
    end if;

    select coalesce(jsonb_agg(to_jsonb(candidate)
        order by candidate.priority desc, candidate.recency desc, candidate.id), '[]')
    into selected from (
        select a.*, coalesce(case when stage = 'summary' then x.summary_attempts else x.insight_attempts end, 0) as attempts,
            case when stage = 'insight' then scoring.importance
                 when a.category = 'ai-security' then 1 else 0 end as priority,
            case when a.content_revision > a.collected_at then a.content_revision
                else coalesce(a.published_at, a.collected_at) end as recency
        from public.articles a
        left join public.article_analysis x on x.article_id = a.id and x.article_revision = a.content_revision
        cross join lateral (
            select case when x.metadata->>'importance' ~ '^(100|[0-9]{1,2})$'
                then (x.metadata->>'importance')::integer else 0 end as importance
        ) scoring
        where a.content_revision >= activation
            and (coalesce(a.published_at, a.collected_at) >= now() - make_interval(days => recent_days)
                or (a.content_revision > a.collected_at and a.content_revision >= now() - make_interval(days => recent_days)))
            and (x.next_attempt_at is null or x.next_attempt_at <= now())
            and (
                (stage = 'summary' and x.summary is null and coalesce(x.summary_attempts, 0) < max_attempts)
                or (stage = 'insight' and x.summary is not null and x.metadata->>'why_it_matters' is null
                    and scoring.importance >= importance_threshold
                    and x.insight_attempts < max_attempts)
            )
        order by priority desc, recency desc, a.id
        limit allowed
    ) candidate;
    if stage = 'summary' then
        update public.analysis_article_budget set used = used + jsonb_array_length(selected) where quota_day = today;
        update public.analysis_job_runs set article_slots = article_slots + jsonb_array_length(selected)
        where id = run_id;
    end if;
    return selected;
end;
$$;

create function public.write_article_analysis(run_id uuid, requested_id text, revision timestamptz,
    stage text, state text, result jsonb, attempts integer, retry_at timestamptz) returns boolean
language plpgsql security invoker set search_path = '' as $$
begin
    perform 1 from public.analysis_pipeline_control
    where singleton and lease_id = run_id and lease_until > clock_timestamp() for share;
    if not found then
        return false;
    end if;
    perform 1 from public.articles where id = requested_id and content_revision = revision for share;
    if not found then
        return false;
    end if;

    insert into public.article_analysis(article_id, article_revision, status, updated_at)
    values (requested_id, revision, state, clock_timestamp())
    on conflict (article_id) do update set article_revision = excluded.article_revision,
        summary = null, tags = '{}', metadata = '{}', next_attempt_at = null,
        summary_attempts = 0, insight_attempts = 0
    where public.article_analysis.article_revision <> excluded.article_revision;

    update public.article_analysis set status = state, updated_at = clock_timestamp(),
        summary = coalesce(result->>'summary', summary),
        tags = case when result ? 'tags' then array(select jsonb_array_elements_text(result->'tags')) else tags end,
        metadata = metadata || (result - 'summary' - 'tags'),
        summary_attempts = case when stage = 'summary' then attempts else summary_attempts end,
        insight_attempts = case when stage = 'insight' then attempts else insight_attempts end,
        next_attempt_at = retry_at
    where article_id = requested_id and article_revision = revision;
    return found;
end;
$$;

create view public.current_article_analysis with (security_invoker = true) as
select x.article_id, x.article_revision,
    case when x.status = 'processing' and not exists (
        select from public.analysis_pipeline_control where singleton and lease_until > clock_timestamp()
    ) then 'retrying' else x.status end as status,
    x.summary, x.tags, x.updated_at, x.metadata
from public.article_analysis x join public.articles a
    on x.article_id = a.id and x.article_revision = a.content_revision;

revoke all on public.current_article_analysis from public, anon, authenticated;
grant select on public.current_article_analysis to service_role;

create function public.save_article_explanation(requested_id text, revision timestamptz,
    depth text, result jsonb) returns boolean
language plpgsql security invoker set search_path = '' as $$
begin
    perform 1 from public.articles where id = requested_id and content_revision = revision for share;
    if not found then
        return false;
    end if;
    insert into public.article_analysis (article_id, article_revision, status, metadata, updated_at)
    values (requested_id, revision, 'pending', jsonb_build_object(depth, result), clock_timestamp())
    on conflict (article_id) do update set
        article_revision = excluded.article_revision,
        status = case when public.article_analysis.article_revision = revision then public.article_analysis.status else 'pending' end,
        summary = case when public.article_analysis.article_revision = revision then public.article_analysis.summary end,
        tags = case when public.article_analysis.article_revision = revision then public.article_analysis.tags else '{}' end,
        metadata = case when public.article_analysis.article_revision = revision
            then public.article_analysis.metadata || excluded.metadata else excluded.metadata end,
        summary_attempts = case when public.article_analysis.article_revision = revision then public.article_analysis.summary_attempts else 0 end,
        insight_attempts = case when public.article_analysis.article_revision = revision then public.article_analysis.insight_attempts else 0 end,
        next_attempt_at = case when public.article_analysis.article_revision = revision then public.article_analysis.next_attempt_at end,
        updated_at = excluded.updated_at;
    return true;
end;
$$;

revoke execute on function public.begin_analysis_run(uuid, integer, boolean),
    public.finish_analysis_run(uuid, text, integer, integer, integer, integer),
    public.analysis_candidates(uuid, text, integer, integer, integer, integer, integer),
    public.write_article_analysis(uuid, text, timestamptz, text, text, jsonb, integer, timestamptz),
    public.save_article_explanation(text, timestamptz, text, jsonb)
from public, anon, authenticated;
grant execute on function public.begin_analysis_run(uuid, integer, boolean),
    public.finish_analysis_run(uuid, text, integer, integer, integer, integer),
    public.analysis_candidates(uuid, text, integer, integer, integer, integer, integer),
    public.write_article_analysis(uuid, text, timestamptz, text, text, jsonb, integer, timestamptz),
    public.save_article_explanation(text, timestamptz, text, jsonb)
to service_role;

commit;

