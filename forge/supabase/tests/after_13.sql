\o /dev/null
begin; set local role service_role;
select public.bank_save('ipl', 'ipl|english', '[{"question":"Who won in 2008?","options":["a","Rajasthan","c","d"],"correct_index":1,"source":"haiku"}]', '{ana}');
select public.is('what exists comes with its answer', public.bank_draw('ipl', '{ana}', 10) ->> 'known', '["Who won in 2008? → Rajasthan"]');
select public.is('looking without taking', public.bank_draw('ipl', '{}', 0) ->> 'questions', '[]');
rollback;
\o
