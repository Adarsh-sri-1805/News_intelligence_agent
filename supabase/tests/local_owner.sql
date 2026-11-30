begin;
insert into auth.users(id,email) values
 ('22000000-0000-0000-0000-000000000001','local-owner@example.test'),
 ('22000000-0000-0000-0000-000000000002','other-user@example.test');

set local role service_role;
select public.local_owner_operation('22000000-0000-0000-0000-000000000001', 'save_profile',
    '{"display_name":"Local owner","track_reading_history":false}');
do $$
begin
    if not exists (select 1 from public.profiles where user_id='22000000-0000-0000-0000-000000000001'
        and display_name='Local owner') then raise exception 'Profile owner mapping failed'; end if;
    if exists (select 1 from public.profiles where user_id='22000000-0000-0000-0000-000000000002') then
        raise exception 'Second owner was changed';
    end if;
    if jsonb_array_length(public.local_owner_operation('22000000-0000-0000-0000-000000000001', 'personalized')) <> 0 then
        raise exception 'Unexpected personalized stories';
    end if;
    if public.local_owner_operation('22000000-0000-0000-0000-000000000001', 'briefing')->>'edition' is null then
        raise exception 'Owner briefing was not returned';
    end if;
end;
$$;

set local role anon;
do $$
begin
    if has_function_privilege(current_user,'public.local_owner_operation(uuid,text,jsonb)','execute')
       or has_table_privilege(current_user,'public.bookmarks','select')
       or has_table_privilege(current_user,'public.assistant_turns','select')
       or has_table_privilege(current_user,'public.daily_briefings','select') then
        raise exception 'Anonymous role has access to owner operations or data';
    end if;
end;
$$;

set local role authenticated;
select set_config('request.jwt.claim.sub','22000000-0000-0000-0000-000000000002',true);
do $$
begin
    if has_function_privilege(current_user,'public.local_owner_operation(uuid,text,jsonb)','execute')
       or exists (select from public.profiles where display_name='Local owner') then
        raise exception 'An authenticated user can impersonate or read the local owner';
    end if;
end;
$$;
rollback;

