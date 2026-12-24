-- Only the server (which uses the secret key) may touch push_tokens.
-- The server MUST already have SUPABASE_SECRET_KEY set. See README.md.

begin;

do $$
declare p record;
begin
  for p in select tablename, policyname from pg_policies
           where schemaname = 'public' and tablename = 'push_tokens'
  loop
    execute format('drop policy %I on public.%I', p.policyname, p.tablename);
  end loop;
end $$;

alter table public.push_tokens enable row level security;
revoke all on public.push_tokens from anon, authenticated;
grant select, insert, update, delete on public.push_tokens to service_role;

commit;
