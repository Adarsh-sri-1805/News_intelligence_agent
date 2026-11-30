begin;
insert into auth.users(id,email) values
 ('21000000-0000-0000-0000-000000000001','intel-one@example.test'),
 ('21000000-0000-0000-0000-000000000002','intel-two@example.test');

set local role authenticated;
select set_config('request.jwt.claim.sub','21000000-0000-0000-0000-000000000001',true);
insert into public.user_preferences(user_id, topics, news_alerts) values (auth.uid(), array['AI agents'], true);
insert into public.assistant_turns(user_id,thread_id,question,answer)
values (auth.uid(),'21000000-0000-0000-0000-000000000003','Compare releases','Source lookup');

set local role service_role;
insert into public.news_sources(id,name,feed_url,website_url,category,state)
values ('monitor-test','Test','https://example.test/rss','https://example.test','ai-technology','ok');
insert into public.articles(id,source_id,source,title,description,original_url,canonical_url,published_at,category,collected_at)
values (repeat('9',32),'monitor-test','Test','AI agents: new research','','https://example.test/research','//example.test/research',now(),'ai-technology',now());
update public.articles set description='AI agents updated' where id=repeat('9',32);

set local role authenticated;
do $$
declare
    edition jsonb;
begin
    if (select count(*) from public.news_alerts) <> 1 or jsonb_array_length(public.personalized_news()) <> 1 then
        raise exception 'Monitoring failed to match or deduplicate';
    end if;
    if (select count(*) from public.assistant_turns) <> 1 then raise exception 'Missing owner history'; end if;
    update public.news_alerts set read_at=now();
    edition := public.get_daily_briefing();
    if edition->>'personalized' <> 'true' or jsonb_array_length(edition->'articles') <> 1 then
        raise exception 'The briefing must use followed topics';
    end if;
    if public.get_daily_briefing() is distinct from edition then
        raise exception 'The edition must be cached';
    end if;
    update public.user_preferences set briefing_length=3 where user_id=auth.uid();
    perform public.get_daily_briefing();
    if (select count(*) from public.daily_briefings) <> 1 then
        raise exception 'Adjusting a briefing must reuse its daily record';
    end if;
end;
$$;

select set_config('request.jwt.claim.sub','21000000-0000-0000-0000-000000000002',true);
do $$
begin
    if exists(select from public.news_alerts) or exists(select from public.assistant_turns)
       or exists(select from public.daily_briefings) or jsonb_array_length(public.personalized_news()) <> 0 then
        raise exception 'Cross-account data is readable';
    end if;
    begin
        insert into public.assistant_turns(user_id,thread_id,question,answer)
        values ('21000000-0000-0000-0000-000000000001','21000000-0000-0000-0000-000000000003','Wrong','Wrong');
        raise exception 'Cross-account chat write succeeded';
    exception when insufficient_privilege then null;
    end;
end;
$$;
rollback;

