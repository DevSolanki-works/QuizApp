\o /dev/null
select public.expect('rankings still load','anon',null,'select * from public.leaderboard','3');
select public.expect('public cannot change Ana','anon',null,'update public.leaderboard set coins = 0 where google_id = ''ana''','0');
select public.expect('public cannot save a row','anon',null,'insert into public.leaderboard(google_id,display_name,coins,trophies) values (''ana'',''x'',9,9) on conflict (google_id) do update set coins = excluded.coins','denied');
select public.expect('Ben cannot change Ana','authenticated','b','update public.leaderboard set coins = 0 where google_id = ''ana''','0');
select public.expect('Ben cannot upsert over Ana','authenticated','b','insert into public.leaderboard(google_id,display_name,coins,trophies) values (''ana'',''x'',9,9) on conflict (google_id) do update set coins = excluded.coins','denied');
select public.expect('Ben cannot rename his row to a new id','authenticated','b','update public.leaderboard set google_id = ''zed'' where google_id = ''ben''','denied');
select public.expect('Ben cannot delete Ana','authenticated','b','delete from public.leaderboard where google_id = ''ana''','0');
select public.expect('Ana saves her score','authenticated','a','insert into public.leaderboard(google_id,display_name,coins,trophies) values (''ana'',''x'',9,9) on conflict (google_id) do update set coins = excluded.coins','1');
select public.expect('Cat saves her score (Apple)','authenticated','c','insert into public.leaderboard(google_id,display_name,coins,trophies) values (''apple:cat'',''x'',9,9) on conflict (google_id) do update set coins = excluded.coins','1');
select public.expect('Ana deletes her account','authenticated','a','delete from public.leaderboard where google_id = ''ana''','1');
select public.expect('an email sign-up is nobody','authenticated','d','insert into public.leaderboard(google_id,display_name,coins,trophies) values (''ana'',''x'',9,9) on conflict (google_id) do update set coins = excluded.coins','denied');
select public.expect('website donation form works','anon',null,'insert into public.donations(display_name,google_id,amount_inr,upi_txn_id) values (''x'',null,50,''t1'')','1');
select public.expect('donation cannot be pre-approved','anon',null,'insert into public.donations(display_name,google_id,amount_inr,upi_txn_id,status) values (''x'',null,50,''t1'',''approved'')','denied');
select public.expect('donation cannot be negative','anon',null,'insert into public.donations(display_name,google_id,amount_inr,upi_txn_id) values (''x'',null,-5,''t1'')','denied');
select public.expect('donation cannot name someone else','authenticated','b','insert into public.donations(display_name,google_id,amount_inr,upi_txn_id) values (''x'',''ana'',50,''t1'')','denied');
select public.expect('payment references are private','anon',null,'select * from public.donations','0');
select public.expect('donor list still loads','anon',null,'select * from public.donor_leaderboard','1');
select public.expect('setup helper is not callable','anon',null,'select public.rls_auto_enable()','denied');
select public.expect('server still works on the public key','anon',null,'select * from public.push_tokens','1');
\o
