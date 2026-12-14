-- View: public.testmview_vacuum_18

-- DROP MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18;

CREATE MATERIALIZED VIEW IF NOT EXISTS public.testmview_vacuum_18
WITH (
    FILLFACTOR = 80,
    autovacuum_enabled = TRUE,
    autovacuum_vacuum_threshold = 100
)
TABLESPACE pg_default
AS
 SELECT 3 AS col1
WITH NO DATA;

ALTER TABLE IF EXISTS public.testmview_vacuum_18
    OWNER TO <OWNER>;
