-- After 12_saved_duels.sql: only the server saves and finds games to play against.

\o /dev/null
select public.expect('players cannot read saved duels','authenticated','a','select * from public.saved_duels','denied');
select public.expect('nor save one','authenticated','a','select public.duel_save(''ben'', gen_random_uuid(), ''Science'', ''[]'', ''[]'', 5, true)','denied');
select public.expect('nor look for rivals','anon',null,'select public.duel_rivals(''ana'', ''Ana'', 0)','denied');

begin; set local role service_role;
create function pg_temp.save(who text, deck int, playable boolean default true) returns void language sql as
  $$ select public.duel_save(who, ('00000000-0000-0000-0000-' || lpad(deck::text, 12, '0'))::uuid, 'Science', '["q1"]', '[["A", 3000, 125]]', 5, playable) $$;
create function pg_temp.rivals(who text, called text) returns text language sql as
  $$ select coalesce(string_agg((r ->> 'name') || right(r ->> 'deck', 2), ' ' order by r ->> 'deck'), '') from jsonb_array_elements(public.duel_rivals(who, called, 0)) r $$;

select pg_temp.save('ben', 1), pg_temp.save('ben', 2, false);
select public.is('a rival, without the poor game', pg_temp.rivals('ana', 'Ana'), 'Ben01');
select public.is('never your own', pg_temp.rivals('ben', 'Ben'), '');
select public.is('nor your own name', pg_temp.rivals('ana', ' BEN'), '');
select public.is('what the server gets', (select string_agg(k, ' ' order by k) from jsonb_object_keys(public.duel_rivals('ana', 'Ana', 0) -> 0) k),
  'answers correct days deck name questions topic trophies');
select pg_temp.save('ana', 1, false);
select public.is('nor questions you have had', pg_temp.rivals('ana', 'Ana'), '');
select pg_temp.save('nobody', 9);
select public.is('unknown accounts save nothing', (select count(*)::text from public.saved_duels where google_id = 'nobody'), '0');
select pg_temp.save('ben', n) from generate_series(10, 40) n;
select public.is('twenty are kept', (select count(*)::text from public.saved_duels where google_id = 'ben'), '20');
select public.is('the newest', (select min(right(deck::text, 2)) from public.saved_duels where google_id = 'ben'), '21');
select public.is('five at most', jsonb_array_length(public.duel_rivals('ana', 'Ana', 0))::text, '5');
update public.saved_duels set created_at = now() - interval '181 days' where google_id = 'ana';
select pg_temp.save('ben', 41);
select public.is('old ones go', (select count(*)::text from public.saved_duels where google_id = 'ana'), '0');
select public.wallet_delete('ben');
select public.is('a deleted account takes its games along', (select count(*)::text from public.saved_duels), '0');
rollback;
\o
