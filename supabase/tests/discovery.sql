-- Run after all three migrations against a disposable database.
begin;
set local role service_role;

insert into public.news_sources(id, name, feed_url, website_url, category, state)
values ('discovery-one', 'Publisher One', 'https://one.example/feed', 'https://one.example/', 'ai-technology', 'ok'),
       ('discovery-two', 'Publisher Two', 'https://two.example/feed', 'https://two.example/', 'ai-security', 'ok');

insert into public.articles(id, source_id, source, title, description, original_url, canonical_url,
    published_at, category, collected_at)
values
    (repeat('1', 32), 'discovery-one', 'Publisher One', 'AI model research', 'Report',
        'https://one.example/a', '//one.example/a', '2026-11-27 23:00:00+00', 'ai-technology', now()),
    (repeat('2', 32), 'discovery-one', 'Publisher One', 'New systems report', 'AI model developments',
        'https://one.example/b', '//one.example/b', '2026-11-28 00:00:00+00', 'ai-technology', now()),
    (repeat('3', 32), 'discovery-two', 'Publisher Two', 'AI security notes', 'AI model safety',
        'https://two.example/a', '//two.example/a', null, 'ai-security', now());

insert into public.article_analysis(article_id, article_revision, status, metadata)
select id, content_revision, 'summarized', '{"importance":91,"relevance":80}'
from public.articles where id = repeat('1', 32);

do $$
declare
    results jsonb;
begin
    results := public.discover_news_articles('ai-technology', 'AI model', 'relevance', 1, 1,
        'discovery-one', null, null, null);
    if results->>'total' is distinct from '2' or results#>>'{items,0,id}' is distinct from repeat('1', 32) then
        raise exception 'Relevance ranking or total is incorrect: %', results;
    end if;
    results := public.discover_news_articles('ai-technology', '', 'newest', 1, 12,
        'discovery-one', '2026-11-28', '2026-11-28', null);
    if results->>'total' is distinct from '1' or results#>>'{items,0,id}' is distinct from repeat('2', 32) then
        raise exception 'Inclusive UTC publication date filtering is incorrect: %', results;
    end if;
    results := public.discover_news_articles(null, '', 'newest', 1, 12, null, null, null, 80);
    if results->>'total' is distinct from '1' or results#>>'{items,0,id}' is distinct from repeat('1', 32) then
        raise exception 'Importance must use the current analysis score: %', results;
    end if;
end;
$$;

set local role anon;
do $$
begin
    if has_function_privilege(current_user,
        'public.discover_news_articles(text,text,text,bigint,integer,text,date,date,integer)', 'execute') then
        raise exception 'Discovery RPC must be restricted to the backend';
    end if;
end;
$$;

rollback;

