-- Run against a disposable database after applying the migration.
begin;

insert into auth.users (id, email) values
    ('10000000-0000-0000-0000-000000000001', 'news-one@example.test'),
    ('10000000-0000-0000-0000-000000000002', 'news-two@example.test');

set local role service_role;

do $$
declare
    sources jsonb := '[{"id":"test","name":"Test","feed_url":"https://example.test/rss","website_url":"https://example.test","category":"ai-technology","state":"ok","checked_at":"2026-11-28T00:00:00Z","article_count":2}]';
    articles jsonb := '[
        {"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","source_id":"test","source":"Test","title":"AI Model One","description":"Systems benchmark","original_url":"https://example.test/1","canonical_url":"//example.test/1","published_at":"2026-11-27T00:00:00Z","category":"ai-technology","collected_at":"2026-11-28T00:00:00Z"},
        {"id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","source_id":"test","source":"Test","title":"AI Model Two","description":"Security benchmark","original_url":"https://example.test/2","canonical_url":"//example.test/2","published_at":"2026-11-28T00:00:00Z","category":"ai-security","collected_at":"2026-11-28T00:00:00Z"}]';
    result jsonb;
begin
    if public.store_collection(sources, articles, '2026-11-28', '2026-11-28', false) <> 2 then
        raise exception 'Collection inserts articles';
    end if;
    if public.store_collection(sources, articles, '2026-11-28', '2026-11-28', true) <> 0 then
        raise exception 'Repeated collection must be idempotent for articles';
    end if;
    if public.store_collection(sources, jsonb_build_array(
        articles->0 || '{"id":"cccccccccccccccccccccccccccccccc","canonical_url":"//example.test/3","title":"AI Model One!"}'::jsonb
    ), '2026-11-28', '2026-11-28', false) <> 0 then
        raise exception 'Normalized duplicate titles must be rejected';
    end if;
    select public.list_news_articles(null, 'benchmark', false, 2, 1) into result;
    if result->>'total' <> '2' or result#>>'{items,0,id}' <> repeat('a', 32) then
        raise exception 'Search pagination or ordering failed';
    end if;
    select public.list_news_articles('ai-security', 'security', true, 1, 1) into result;
    if result->>'total' <> '1' or result#>>'{items,0,id}' <> repeat('b', 32) then
        raise exception 'Category search failed';
    end if;
    if (select count(*) from public.collection_runs where source_results @> '[{"id":"test"}]') <> 3
        or (select count(*) from public.api_usage where provider = 'test') <> 3 then
        raise exception 'Collection or usage metadata is missing';
    end if;
end;
$$;

set local role anon;
do $$
begin
    if (select count(*) from public.articles where id in (repeat('a',32),repeat('b',32))) <> 2 then
        raise exception 'Anonymous news access failed';
    end if;
    if has_table_privilege(current_user, 'public.bookmarks', 'select')
        or has_function_privilege(current_user, 'public.record_article_read(text)', 'execute') then
        raise exception 'Anonymous private access';
    end if;
end;
$$;

set local role authenticated;
select set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000001', true);
insert into public.bookmarks (user_id, article_id) values (auth.uid(), repeat('a', 32));
select public.save_account_settings('One', true);
select public.record_article_read(repeat('a', 32));
select public.record_article_read(repeat('a', 32));
select public.save_account_settings('User One', false);
select public.record_article_read(repeat('b', 32));

do $$
begin
    if (select count(*) from public.reading_history) <> 1 then
        raise exception 'Reading history duplicates or tracking preference ignored';
    end if;
    if (select display_name from public.profiles where user_id = auth.uid()) is distinct from 'User One' then
        raise exception 'Profile update did not persist';
    end if;
end;
$$;

select set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000002', true);
do $$
begin
    if exists (select 1 from public.bookmarks) or exists (select 1 from public.reading_history)
        or exists (select 1 from public.profiles) or exists (select 1 from public.user_preferences) then
        raise exception 'Cross-user data read succeeded';
    end if;
    begin
        insert into public.bookmarks (user_id, article_id)
            values ('10000000-0000-0000-0000-000000000001', repeat('b',32));
        raise exception 'Cross-user write succeeded';
    exception when insufficient_privilege then
        null;
    end;
    if has_table_privilege(current_user, 'public.collection_runs', 'select')
        or has_function_privilege(current_user, 'public.store_collection(jsonb,jsonb,timestamptz,timestamptz,boolean)', 'execute') then
        raise exception 'Private collection operations are exposed';
    end if;
end;
$$;

rollback;

