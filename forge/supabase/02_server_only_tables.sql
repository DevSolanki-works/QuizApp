-- Only the server (which uses the secret key) may touch these tables.
-- The server MUST already have SUPABASE_SECRET_KEY set. See README.md.

begin;

do $$
declare p record;
begin
  for p in select tablename, policyname from pg_policies
           where schemaname = 'public' and tablename in ('push_tokens', 'challenges')
  loop
    execute format('drop policy %I on public.%I', p.policyname, p.tablename);
  end loop;
end $$;

alter table public.push_tokens enable row level security;
alter table public.challenges  enable row level security;
revoke all on public.push_tokens, public.challenges from anon, authenticated;
grant select, insert, update, delete on public.push_tokens, public.challenges to service_role;

commit;
