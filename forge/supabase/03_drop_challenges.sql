-- PERMANENT: deletes the challenges table and its daily cleanup job.
-- Challenge a Friend was removed from the app and server in December 2026.
-- Run only after the server without it is live. There is no undo file.

begin;

select cron.unschedule(jobid) from cron.job where jobname = 'delete-expired-challenges';
drop table if exists public.challenges;

commit;
