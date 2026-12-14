-- Table: public.table_vacuum_without_enabled

-- DROP TABLE IF EXISTS public.table_vacuum_without_enabled;

CREATE TABLE IF NOT EXISTS public.table_vacuum_without_enabled
(
    col_a text COLLATE pg_catalog."default"
)

WITH (
    autovacuum_vacuum_threshold = 100,
    toast.autovacuum_vacuum_threshold = 200
)
TABLESPACE pg_default;

ALTER TABLE IF EXISTS public.table_vacuum_without_enabled
    OWNER to enterprisedb;
