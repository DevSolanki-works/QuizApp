\o /dev/null
select public.expect('public cannot read push tokens','anon',null,'select * from public.push_tokens','denied');
select public.expect('players cannot read push tokens','authenticated','b','select * from public.push_tokens','denied');
select public.expect('public cannot delete push tokens','anon',null,'delete from public.push_tokens','denied');
select public.expect('public cannot write challenges','anon',null,'insert into public.challenges values (''X'')','denied');
select public.expect('server reads push tokens','service_role',null,'select * from public.push_tokens','1');
select public.expect('server writes challenges','service_role',null,'insert into public.challenges values (''X'')','1');
\o
