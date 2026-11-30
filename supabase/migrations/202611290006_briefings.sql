begin;
alter table public.user_preferences
    add column briefing_length integer not null default 5 check (briefing_length in (3, 5, 8));
create table public.daily_briefings (
    user_id uuid not null references auth.users(id) on delete cascade,
    edition date not null,
    preference_key text not null,
    content jsonb not null,
    primary key (user_id, edition)
);
alter table public.daily_briefings enable row level security;
revoke all on public.daily_briefings from public, anon, authenticated;
grant select on public.daily_briefings to authenticated;
create policy briefing_owner on public.daily_briefings for select to authenticated using ((select auth.uid()) = user_id);

create function public.get_daily_briefing() returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
    subscriber uuid := auth.uid();
    today date := (now() at time zone 'UTC')::date;
    limit_stories integer := 5;
    follows text[] := '{}';
    cache_key text;
    result jsonb;
    stories jsonb;
begin
    if subscriber is null then raise insufficient_privilege; end if;

    select briefing_length, topics || companies into limit_stories, follows
    from public.user_preferences where user_id = subscriber;
    limit_stories := coalesce(limit_stories, 5);
    follows := coalesce(follows, '{}');
    cache_key := md5(limit_stories::text || to_jsonb(follows)::text);

    select content into result from public.daily_briefings
    where user_id = subscriber and edition = today and preference_key = cache_key;
    if found then return result; end if;

    if cardinality(follows) > 0 then
        select coalesce(jsonb_agg(item order by position), '[]'::jsonb) into stories
        from (
            select item, position from jsonb_array_elements(public.personalized_news()) with ordinality as arr(item,position)
            where coalesce((item->>'published_at')::timestamptz,(item->>'collected_at')::timestamptz) >= now() - interval '7 days'
            order by position limit limit_stories
        ) relevant;
    else
        select coalesce(jsonb_agg(to_jsonb(story) order by coalesce(story.published_at, story.collected_at) desc, story.id), '[]'::jsonb)
        into stories from (
            select id,title,description,source,original_url,image_url,published_at,category,collected_at
            from public.articles where coalesce(published_at,collected_at) >= now() - interval '7 days'
            order by coalesce(published_at,collected_at) desc,id limit limit_stories
        ) story;
    end if;

    result := jsonb_build_object('edition', today, 'generated_at', now(), 'personalized', cardinality(follows) > 0, 'articles', stories);
    if jsonb_array_length(stories) = 0 then return result; end if;

    insert into public.daily_briefings(user_id,edition,preference_key,content) values (subscriber,today,cache_key,result)
    on conflict(user_id,edition) do update set preference_key=excluded.preference_key,content=excluded.content
    where public.daily_briefings.preference_key <> excluded.preference_key;
    select content into result from public.daily_briefings where user_id=subscriber and edition=today;
    delete from public.daily_briefings where user_id=subscriber and edition < today - 14;
    return result;
end;
$$;
revoke execute on function public.get_daily_briefing() from public, anon, authenticated;
grant execute on function public.get_daily_briefing() to authenticated;
commit;

