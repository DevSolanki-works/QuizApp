-- How often each video link (/get?from=NAME) is opened: one total per link and day.
-- Nothing about who opened it. Only the server can write or read it.
-- Adds one table and one function; touches nothing that exists.
--
-- To read it: open the table "link_taps" in the Supabase table editor, or
--   select link, sum(taps) from link_taps group by link order by 2 desc;

begin;

create table public.link_taps (
  day  date not null,  -- in India
  link text not null check (link ~ '^[a-z0-9_-]{1,30}$'),
  taps integer not null default 0,
  primary key (day, link)
);

alter table public.link_taps enable row level security;
revoke all on public.link_taps from anon, authenticated;
grant select, insert, update, delete on public.link_taps to service_role;

-- Count one. At most 100 different names a day, so made-up ones can't fill the database.
create function public.link_tap(p_link text)
returns void
language plpgsql
set search_path = ''
as $$
declare
  today date := (now() at time zone 'Asia/Kolkata')::date;
begin
  update public.link_taps set taps = taps + 1 where day = today and link = p_link;
  if found then
    return;
  end if;
  perform pg_advisory_xact_lock(hashtext('link_tap'));
  if (select count(*) from public.link_taps where day = today) >= 100 then
    return;
  end if;
  insert into public.link_taps as t (day, link, taps) values (today, p_link, 1)
    on conflict (day, link) do update set taps = t.taps + 1;
end;
$$;

revoke all on function public.link_tap(text) from public, anon, authenticated;
grant execute on function public.link_tap(text) to service_role;

commit;
