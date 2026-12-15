CREATE TABLE public.table_vacuum_settings_19
(
    col_a text
)

WITH (
    autovacuum_enabled = TRUE,
    autovacuum_parallel_workers = 2
);

ALTER TABLE IF EXISTS public.table_vacuum_settings_19
    OWNER to <OWNER>;
