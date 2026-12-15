ALTER MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18 SET(
    autovacuum_vacuum_insert_threshold = 3000
);
ALTER MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18 RESET(
    vacuum_truncate
);
