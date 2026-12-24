\o /dev/null
select public.expect('the hole: anyone changes Ana','anon',null,'update public.leaderboard set coins = 0 where google_id = ''ana''','1');
select public.expect('the hole: anyone reads push tokens','anon',null,'select * from public.push_tokens','1');
\o
