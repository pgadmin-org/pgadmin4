-- View: public.testmview_vacuum_18

-- DROP MATERIALIZED VIEW IF EXISTS public.testmview_vacuum_18;

CREATE MATERIALIZED VIEW IF NOT EXISTS public.testmview_vacuum_18
TABLESPACE pg_default
AS
 SELECT 1 AS col1
WITH NO DATA;

ALTER TABLE IF EXISTS public.testmview_vacuum_18
    OWNER TO <OWNER>;
