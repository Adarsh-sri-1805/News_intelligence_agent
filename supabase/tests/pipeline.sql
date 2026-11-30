-- Run against a disposable database after applying both migrations.
begin;
set local role service_role;

do $$
declare
    first_run uuid := '20000000-0000-0000-0000-000000000001';
    second_run uuid := '20000000-0000-0000-0000-000000000002';
    third_run uuid := '20000000-0000-0000-0000-000000000003';
    existing_id text := repeat('d', 32);
    new_id text := repeat('e', 32);
    historic_id text := repeat('f', 32);
    revision timestamptz;
    candidates jsonb;
    source_data jsonb;
    new_article jsonb;
begin
    source_data := jsonb_build_array(jsonb_build_object(
        'id', 'pipeline-test', 'name', 'Pipeline test', 'feed_url', 'https://test.example/rss',
        'website_url', 'https://test.example', 'category', 'ai-technology', 'state', 'ok',
        'checked_at', clock_timestamp(), 'article_count', 1
    ));
    insert into public.news_sources(id, name, feed_url, website_url, category, state)
    values ('pipeline-test', 'Pipeline test', 'https://test.example/rss', 'https://test.example', 'ai-technology', 'ok');
    insert into public.articles(id, source_id, source, title, description, original_url, canonical_url,
        published_at, category, collected_at)
    values (existing_id, 'pipeline-test', 'Pipeline test', 'Existing AI article', 'Old summary evidence',
        'https://test.example/old', '//test.example/old', now(), 'ai-technology', now() - interval '1 minute');
    insert into public.article_analysis(article_id, article_revision, status, summary)
    select id, content_revision, 'summarized', 'Existing valid summary' from public.articles where id = existing_id;

    if not public.begin_analysis_run(first_run, 100, true)
       or public.begin_analysis_run(second_run, 100, true) then
        raise exception 'Overlapping run was not prevented';
    end if;

    new_article := jsonb_build_object(
        'id', new_id, 'source_id', 'pipeline-test', 'source', 'Pipeline test', 'title', 'New AI launch',
        'description', 'Current evidence', 'original_url', 'https://test.example/new',
        'canonical_url', '//test.example/new', 'published_at', now(), 'category', 'ai-technology', 'collected_at', clock_timestamp()
    );
    perform public.store_collection(source_data, jsonb_build_array(
        new_article, new_article || jsonb_build_object('id', historic_id, 'title', 'Historic AI launch',
            'original_url', 'https://test.example/historic', 'canonical_url', '//test.example/historic',
            'published_at', now() - interval '30 days')
    ), now(), now(), false);
    candidates := public.analysis_candidates(first_run, 'summary', 3, 1, 7, 80, 3);
    if jsonb_array_length(candidates) <> 1 or candidates#>>'{0,id}' is distinct from new_id then
        raise exception 'Expected only the newly ingested recent article: %', candidates;
    end if;
    revision := (candidates#>>'{0,content_revision}')::timestamptz;
    if not public.write_article_analysis(first_run, new_id, revision, 'summary', 'summarized',
        '{"summary":"New brief","importance":92,"tags":["release"]}', 1, null) then
        raise exception 'Could not persist summary';
    end if;
    if not public.save_article_explanation(new_id, revision, 'technical', '{"explanation":"Test"}') then
        raise exception 'Could not persist explanation';
    end if;

    candidates := public.analysis_candidates(first_run, 'insight', 1, 1, 7, 80, 3);
    if candidates#>>'{0,id}' is distinct from new_id then
        raise exception 'Importance ordering did not select the story';
    end if;
    if not public.write_article_analysis(first_run, new_id, revision, 'insight', 'analyzed',
        '{"why_it_matters":"High impact","citations":[{"source":"Test","url":"https://test.example/new"}]}', 1, null) then
        raise exception 'Could not persist story insight';
    end if;

    perform public.store_collection(source_data, jsonb_build_array(new_article), now(), now(), false);
    if not exists (select from public.current_article_analysis where article_id = new_id
        and summary = 'New brief' and metadata ? 'technical' and metadata ? 'citations') then
        raise exception 'Unchanged feed must preserve the analysis';
    end if;
    perform public.finish_analysis_run(first_run, 'completed', 1, 1, 0, 0);
    if not public.begin_analysis_run(second_run, 100, true) then
        raise exception 'Finished run kept its lease';
    end if;
    perform public.store_collection(source_data, jsonb_build_array(new_article || jsonb_build_object(
        'description', 'Updated evidence', 'collected_at', clock_timestamp())), now(), now(), false);
    if exists (select from public.current_article_analysis where article_id = new_id) then
        raise exception 'Changed evidence should hide a stale summary';
    end if;
    if public.write_article_analysis(second_run, new_id, revision, 'summary', 'summarized', '{"summary":"Stale"}', 1, null) then
        raise exception 'Obsolete revision write succeeded';
    end if;
    if public.analysis_candidates(second_run, 'summary', 3, 1, 7, 80, 3) <> '[]' then
        raise exception 'UTC daily article budget should include prior runs';
    end if;
    candidates := public.analysis_candidates(second_run, 'summary', 3, 2, 7, 80, 3);
    if jsonb_array_length(candidates) <> 1 or candidates#>>'{0,id}' is distinct from new_id then
        raise exception 'Changed article should be eligible for analysis: %', candidates;
    end if;
    if not exists (select from public.current_article_analysis where article_id = existing_id
        and summary = 'Existing valid summary') then
        raise exception 'Existing valid analysis was lost';
    end if;

    update public.analysis_pipeline_control set lease_until = now() - interval '1 second';
    if not public.begin_analysis_run(third_run, 100, true) then
        raise exception 'Interrupted run could not be recovered';
    end if;
    if not exists (select from public.analysis_job_runs where id = second_run and status = 'interrupted') then
        raise exception 'Expired run was not marked interrupted';
    end if;
end;
$$;

set local role authenticated;
do $$
begin
    if has_table_privilege(current_user, 'public.analysis_job_runs', 'select')
       or has_table_privilege(current_user, 'public.current_article_analysis', 'select')
       or has_function_privilege(current_user, 'public.begin_analysis_run(uuid,integer,boolean)', 'execute') then
        raise exception 'Analysis administration is exposed to end users';
    end if;
end;
$$;

rollback;

