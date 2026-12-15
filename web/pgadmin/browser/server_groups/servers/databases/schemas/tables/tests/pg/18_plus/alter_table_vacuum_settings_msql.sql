ALTER TABLE IF EXISTS public.table_vacuum_settings_18 SET (
    vacuum_truncate = true
);
ALTER TABLE IF EXISTS public.table_vacuum_settings_18 RESET (
    autovacuum_vacuum_max_threshold
);
