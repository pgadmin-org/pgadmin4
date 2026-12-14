DROP MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18;
CREATE MATERIALIZED VIEW IF NOT EXISTS public.testmview_vacuum_18
WITH(
    autovacuum_enabled = true,
    autovacuum_vacuum_insert_threshold = 3000
)
TABLESPACE pg_default
 AS
SELECT 2 AS col1
 WITH NO DATA;

ALTER TABLE IF EXISTS public.testmview_vacuum_18
  OWNER TO <OWNER>;
