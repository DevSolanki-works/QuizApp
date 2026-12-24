-- Read-only. Run each query on its own and save the results.

-- 1. Today's rules.
select tablename, policyname, cmd, roles, qual, with_check
from pg_policies
where schemaname = 'public'
order by tablename, cmd;

-- 2. Leaderboard rows with no matching sign-in. These players can't save
--    scores after 01 until they sign in again in the app. Old test rows and
--    people who stopped playing before August 2026 are expected here.
select l.google_id, l.display_name, l.updated_at
from public.leaderboard l
where not exists (
  select 1 from auth.identities i
  where l.google_id = case i.provider
    when 'google' then i.provider_id
    when 'apple'  then 'apple:' || i.provider_id
  end
)
order by l.updated_at desc;

-- 3. The donations.status default must be 'pending'.
select column_name, data_type, column_default
from information_schema.columns
where table_schema = 'public' and table_name = 'donations'
order by ordinal_position;
