-- Table: public.table_vacuum_settings_18

-- DROP TABLE IF EXISTS public.table_vacuum_settings_18;

CREATE TABLE IF NOT EXISTS public.table_vacuum_settings_18
(
    col_a text COLLATE pg_catalog."default"
)

WITH (
    autovacuum_enabled = TRUE,
    autovacuum_vacuum_insert_scale_factor = 0.25,
    autovacuum_vacuum_insert_threshold = 2000,
    autovacuum_vacuum_max_threshold = 50000000,
    vacuum_max_eager_freeze_failure_rate = 0.05,
    vacuum_truncate = false,
    toast.autovacuum_vacuum_max_threshold = 40000000,
    toast.vacuum_truncate = false
)
TABLESPACE pg_default;

ALTER TABLE IF EXISTS public.table_vacuum_settings_18
    OWNER to <OWNER>;
