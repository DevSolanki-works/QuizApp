-- Emergency only: puts back the open rules that 01 replaced.
begin;
do $$
declare p record;
begin
  for p in select tablename, policyname from pg_policies
           where schemaname = 'public' and tablename in ('leaderboard', 'donations')
  loop
    execute format('drop policy %I on public.%I', p.policyname, p.tablename);
  end loop;
end $$;
create policy "open read"   on public.leaderboard for select using (true);
create policy "open insert" on public.leaderboard for insert with check (true);
create policy "open update" on public.leaderboard for update using (true) with check (true);
create policy "open read"   on public.donations for select using (true);
create policy "open insert" on public.donations for insert with check (true);
commit;
