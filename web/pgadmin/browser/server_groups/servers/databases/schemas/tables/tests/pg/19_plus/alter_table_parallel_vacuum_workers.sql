-- Table: public.table_vacuum_settings_19

-- DROP TABLE IF EXISTS public.table_vacuum_settings_19;

CREATE TABLE IF NOT EXISTS public.table_vacuum_settings_19
(
    col_a text COLLATE pg_catalog."default"
)

WITH (
    autovacuum_enabled = TRUE,
    autovacuum_parallel_workers = 0
)
TABLESPACE pg_default;

ALTER TABLE IF EXISTS public.table_vacuum_settings_19
    OWNER to <OWNER>;
