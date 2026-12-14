DROP MATERIALIZED VIEW IF EXISTS public.testmview_recreate;
CREATE MATERIALIZED VIEW IF NOT EXISTS public.testmview_recreate
TABLESPACE pg_default
 AS
SELECT 5 AS col1, 6 AS col2
 WITH DATA;

ALTER TABLE IF EXISTS public.testmview_recreate
  OWNER TO <OWNER>;

COMMENT ON MATERIALIZED VIEW public.testmview_recreate
    IS 'comment2';

REVOKE ALL ON TABLE public.testmview_recreate FROM <OWNER>;

REVOKE ALL ON TABLE public.testmview_recreate FROM PUBLIC;

GRANT SELECT ON TABLE public.testmview_recreate TO <OWNER>;

GRANT INSERT ON TABLE public.testmview_recreate TO PUBLIC;

CREATE INDEX testmview_recreate_expr_idx
    ON public.testmview_recreate USING btree
    ((col1 + col2) ASC NULLS LAST)
;

CREATE UNIQUE INDEX testmview_recreate_idx
    ON public.testmview_recreate USING btree
    (col1 ASC NULLS LAST)
    WITH (fillfactor='70')
;

ALTER TABLE IF EXISTS public.testmview_recreate
    CLUSTER ON testmview_recreate_idx;
COMMENT ON INDEX public.testmview_recreate_idx
    IS 'index comment';
