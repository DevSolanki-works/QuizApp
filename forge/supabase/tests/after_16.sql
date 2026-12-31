\o /dev/null
select public.expect('public cannot read link taps','anon',null,'select * from public.link_taps','denied');
select public.expect('public cannot write link taps','anon',null,'insert into public.link_taps (day,link,taps) values (current_date,''x'',9)','denied');
select public.expect('players cannot read link taps','authenticated','b','select * from public.link_taps','denied');
select public.expect('nobody can count without the server','anon',null,'select public.link_tap(''x'')','denied');
select public.expect('players cannot count without the server','authenticated','b','select public.link_tap(''x'')','denied');

begin; set local role service_role;
select public.link_tap('youtube-run');
select public.link_tap('youtube-run');
select public.link_tap('instagram-run');
select public.is('taps add up per link', (select string_agg(link || '=' || taps, ',' order by link) from public.link_taps), 'instagram-run=1,youtube-run=2');
select public.link_tap('made-up-' || n) from generate_series(1, 150) n;
select public.is('made-up names stop at 100 a day', (select count(*)::text from public.link_taps), '100');
select public.link_tap('youtube-run');
select public.is('known links still count then', (select taps::text from public.link_taps where link = 'youtube-run'), '3');
rollback;
\o
