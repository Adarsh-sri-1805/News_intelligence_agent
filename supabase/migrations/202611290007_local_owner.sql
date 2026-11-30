begin;

-- Existing UUIDs and foreign keys are retained. The backend chooses the UUID.
create function public.local_owner_operation(owner_id uuid, operation text, payload jsonb default '{}')
returns jsonb language plpgsql security definer set search_path = '' as $$
begin
    if not exists (select 1 from auth.users where id = owner_id) then
        raise exception 'Configured owner UUID does not exist';
    end if;
    perform set_config('request.jwt.claim.sub', owner_id::text, true);
    case operation
        when 'record_read' then
            perform public.record_article_read(payload->>'article_id');
            return 'null'::jsonb;
        when 'save_profile' then
            perform public.save_account_settings(payload->>'display_name', (payload->>'track_reading_history')::boolean);
            return 'null'::jsonb;
        when 'personalized' then return public.personalized_news();
        when 'briefing' then return public.get_daily_briefing();
        else raise exception 'Unsupported owner operation';
    end case;
end;
$$;
revoke execute on function public.local_owner_operation(uuid,text,jsonb) from public, anon, authenticated;
grant execute on function public.local_owner_operation(uuid,text,jsonb) to service_role;
grant select, update on public.news_alerts to service_role;
notify pgrst, 'reload schema';
commit;

