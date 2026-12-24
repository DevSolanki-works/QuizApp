-- Emergency only: puts back the open rules that 02 replaced.
begin;
grant all on public.push_tokens to anon, authenticated;
create policy "open" on public.push_tokens for all using (true) with check (true);
commit;
