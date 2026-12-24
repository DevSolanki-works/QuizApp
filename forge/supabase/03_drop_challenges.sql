-- PERMANENT: deletes the challenges table and its daily cleanup job.
-- Challenge a Friend was removed from the app and server in December 2026.
-- Run on the live database on 2026-12-24, when the table was empty. No undo file.

begin;

select cron.unschedule(jobid) from cron.job where jobname = 'delete-expired-challenges';
drop table if exists public.challenges;

commit;
