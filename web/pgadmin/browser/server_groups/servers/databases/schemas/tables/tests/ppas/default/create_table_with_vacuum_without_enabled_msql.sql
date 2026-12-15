CREATE TABLE public.table_vacuum_without_enabled
(
    col_a text
)

WITH (
    autovacuum_vacuum_threshold = 100,
    toast.autovacuum_vacuum_threshold = 200
);

ALTER TABLE IF EXISTS public.table_vacuum_without_enabled
    OWNER to enterprisedb;
