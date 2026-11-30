begin;

create index articles_source_publication on public.articles (source_id, published_at desc nulls last);

create function public.discover_news_articles(
    topic text, query text, ordering text, page_number bigint, page_size integer,
    publisher text, from_day date, through_day date, minimum_importance integer
)
returns jsonb language sql stable security invoker set search_path = '' as $$
    with terms as (
        select plainto_tsquery('simple', query) as words
    ), ranked as (
        select a.id, a.published_at,
            ts_rank_cd(setweight(to_tsvector('simple', a.title), 'A') ||
                setweight(a.search_document, 'C'), terms.words) as match_rank,
            scores.importance, scores.relevance
        from public.articles a
        cross join terms
        left join public.current_article_analysis x on x.article_id = a.id
        cross join lateral (
            select
                case when x.metadata->>'importance' ~ '^(100|[0-9]{1,2})$'
                    then (x.metadata->>'importance')::integer end as importance,
                case when x.metadata->>'relevance' ~ '^(100|[0-9]{1,2})$'
                    then (x.metadata->>'relevance')::integer end as relevance
        ) scores
        where (topic is null or a.category = topic)
          and (publisher is null or a.source_id = publisher)
          and (from_day is null or a.published_at >= (from_day::timestamp at time zone 'UTC'))
          and (through_day is null or a.published_at < ((through_day + 1)::timestamp at time zone 'UTC'))
          and (minimum_importance is null or scores.importance >= minimum_importance)
          and (btrim(query) = '' or a.search_document @@ terms.words)
    ), numbered as (
        select id, row_number() over (order by
            case when ordering = 'relevance' then match_rank end desc nulls last,
            case when ordering = 'relevance' then relevance end desc nulls last,
            case when ordering = 'importance' then importance end desc nulls last,
            case when ordering = 'oldest' then published_at end asc nulls last,
            case when ordering <> 'oldest' then published_at end desc nulls last,
            case when ordering = 'oldest' then id end asc,
            id desc
        ) as position
        from ranked
    )
    select jsonb_build_object(
        'total', (select count(*) from ranked),
        'items', coalesce((select jsonb_agg(
            to_jsonb(a) - 'canonical_url' - 'title_key' - 'search_document' - 'source_id' - 'content_revision'
            order by n.position)
            from numbered n join public.articles a using (id)
            where n.position > (page_number - 1) * page_size and n.position <= page_number * page_size
        ), '[]'::jsonb)
    );
$$;

revoke execute on function public.discover_news_articles(text, text, text, bigint, integer, text, date, date, integer)
    from public, anon, authenticated;
grant execute on function public.discover_news_articles(text, text, text, bigint, integer, text, date, date, integer)
    to service_role;

commit;

