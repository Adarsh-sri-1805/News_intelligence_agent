begin;

-- The local FastAPI backend uses the service role and scopes each request to LOCAL_OWNER_ID.
grant select, insert on public.assistant_turns to service_role;

commit;
