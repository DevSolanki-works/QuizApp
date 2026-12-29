\o /dev/null
select public.expect('public cannot read feedback','anon',null,'select * from public.feedback','denied');
select public.expect('public cannot write feedback','anon',null,'insert into public.feedback (mood,message,platform) values (''love'',''x'',''ios'')','denied');
select public.expect('players cannot read feedback','authenticated','b','select * from public.feedback','denied');
select public.expect('players cannot go around the server','authenticated','b','select public.feedback_save(''love'',''x'',''ios'')','denied');

begin; set local role service_role;
insert into public.feedback (created_at, mood, message, platform) values (now() - interval '366 days', 'bad', 'old', 'web');
select public.is('the server saves feedback', public.feedback_save('love', 'More cricket!', 'android')::text, 'true');
select public.is('and drops it after a year', (select string_agg(message, ',') from public.feedback), 'More cricket!');
insert into public.feedback (mood, message, platform) select 'bad', 'junk', 'web' from generate_series(1, 299);
select public.is('a flood stops at the daily limit', public.feedback_save('love', 'one more', 'ios')::text, 'false');
update public.feedback set created_at = now() - interval '25 hours';
select public.is('and it opens again a day later', public.feedback_save('love', 'one more', 'ios')::text, 'true');
rollback;
\o
