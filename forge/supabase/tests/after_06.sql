\o /dev/null
select public.expect('public cannot read reports','anon',null,'select * from public.question_reports','denied');
select public.expect('public cannot write reports','anon',null,'insert into public.question_reports (topic,question,options,correct_index,source) values (''t'',''q'',''[]'',0,''bank'')','denied');
select public.expect('players cannot read the summary','authenticated','b','select * from public.reported_questions','denied');
insert into public.question_reports (topic,question,options,correct_index,chosen_index,source) values
  ('t','q','["a","b","c","d"]',0,1,'bank'), ('t','q','["b","a","c","d"]',1,0,'bank'), ('t','q','["a","b","c","d"]',0,null,'bank');
select public.expect('server saves reports','service_role',null,'insert into public.question_reports (topic,question,options,correct_index,source) values (''t'',''q'',''[]'',0,''bank'')','1');
select public.expect('reshuffled copies count as one question','service_role',null,'select * from public.reported_questions where reports = 3 and marked_answer = ''a'' and players_said = array[''b'']','1');
\o
