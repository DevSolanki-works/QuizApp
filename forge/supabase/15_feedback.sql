-- What players write in Settings > Send feedback. Only the server can write or read it.
-- Adds one table and one function; touches nothing that exists.
--
-- To read it, newest first: open the table "feedback" in the Supabase table editor, or
--   select * from feedback order by created_at desc;

begin;

create table public.feedback (
  id         bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  mood       text not null check (mood in ('love', 'okay', 'bad')),
  message    text not null check (length(message) <= 500),  -- may be empty
  platform   text not null check (platform in ('android', 'ios', 'web'))
);
create index on public.feedback (created_at);

alter table public.feedback enable row level security;
revoke all on public.feedback from anon, authenticated;
grant select, insert, update, delete on public.feedback to service_role;

-- Save one message. False when today's limit is reached: however many addresses
-- a flood comes from, it can't fill the database. Messages go after a year, as
-- the privacy page says.
create function public.feedback_save(p_mood text, p_message text, p_platform text)
returns boolean
language plpgsql
set search_path = ''
as $$
begin
  perform pg_advisory_xact_lock(hashtext('feedback_save'));
  delete from public.feedback where created_at < now() - interval '1 year';
  if (select count(*) from public.feedback where created_at > now() - interval '1 day') >= 300 then
    return false;
  end if;
  insert into public.feedback (mood, message, platform) values (p_mood, p_message, p_platform);
  return true;
end;
$$;

revoke all on function public.feedback_save(text, text, text) from public, anon, authenticated;
grant execute on function public.feedback_save(text, text, text) to service_role;

commit;
