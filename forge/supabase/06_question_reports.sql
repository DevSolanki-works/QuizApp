-- Questions players reported as wrong. Only the server can write or read them.
-- Adds one table and one view; touches nothing that exists.
--
-- To see what players reported, most reported first:
--   select * from reported_questions;

begin;

create table public.question_reports (
  id            bigint generated always as identity primary key,
  created_at    timestamptz not null default now(),
  topic         text not null,
  question      text not null,
  options       jsonb not null,
  correct_index smallint not null,
  chosen_index  smallint,          -- what the reporter answered; null if nothing
  source        text not null      -- 'bank' or the model that wrote it
);

alter table public.question_reports enable row level security;
revoke all on public.question_reports from anon, authenticated;
grant select, insert, update, delete on public.question_reports to service_role;

create view public.reported_questions with (security_invoker = true) as
select count(*) as reports,
       question,
       options ->> correct_index as marked_answer,
       array_agg(distinct options ->> chosen_index)
         filter (where chosen_index is not null and chosen_index <> correct_index) as players_said,
       min(topic) as topic,
       source,
       max(created_at) as last_reported
from public.question_reports
group by question, options ->> correct_index, source
order by reports desc, last_reported desc;

revoke all on public.reported_questions from anon, authenticated;
grant select on public.reported_questions to service_role;

commit;
