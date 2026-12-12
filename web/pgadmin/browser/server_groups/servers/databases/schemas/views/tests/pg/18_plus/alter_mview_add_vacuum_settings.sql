-- View: public.testmview_vacuum_18

-- DROP MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18;

CREATE MATERIALIZED VIEW IF NOT EXISTS public.testmview_vacuum_18
WITH (
    autovacuum_enabled = TRUE,
    autovacuum_vacuum_insert_threshold = 2000,
    vacuum_truncate = false
)
TABLESPACE pg_default
AS
 SELECT 1 AS col1
WITH NO DATA;

ALTER TABLE IF EXISTS public.testmview_vacuum_18
    OWNER TO <OWNER>;
