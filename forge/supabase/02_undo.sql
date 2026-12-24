-- Emergency only: puts back the open rules that 02 replaced.
begin;
grant all on public.push_tokens, public.challenges to anon, authenticated;
create policy "open" on public.push_tokens for all using (true) with check (true);
create policy "open" on public.challenges  for all using (true) with check (true);
commit;
