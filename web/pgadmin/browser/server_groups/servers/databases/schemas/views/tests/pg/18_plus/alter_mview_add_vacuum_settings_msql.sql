ALTER MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18 SET(
    autovacuum_enabled = true,
    autovacuum_vacuum_insert_threshold = 2000,
    vacuum_truncate = false
);
