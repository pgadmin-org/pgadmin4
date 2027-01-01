-- View: public.testview_Recreate

-- DROP VIEW public."testview_Recreate";

CREATE OR REPLACE VIEW public."testview_Recreate"
 AS
 SELECT test_view_recreate_table.col1,
    test_view_recreate_table.col2
   FROM test_view_recreate_table;

ALTER TABLE public."testview_Recreate"
    OWNER TO <OWNER>;
COMMENT ON VIEW public."testview_Recreate"
    IS 'view comment';


-- Rule: "testview_Recreate_del" ON public."testview_Recreate"

-- DROP Rule IF EXISTS "testview_Recreate_del" ON public."testview_Recreate";

CREATE RULE "testview_Recreate_del" AS
    ON DELETE TO public."testview_Recreate"
    DO INSTEAD NOTHING;

COMMENT ON RULE "testview_Recreate_del" ON public."testview_Recreate" IS 'rule comment';
CREATE OR REPLACE TRIGGER "testview_Recreate_ins"
    INSTEAD OF INSERT
    ON public."testview_Recreate"
    FOR EACH ROW
    EXECUTE FUNCTION public.testview_recreate_ins();

COMMENT ON TRIGGER "testview_Recreate_ins" ON public."testview_Recreate"
    IS 'trigger comment';

CREATE OR REPLACE TRIGGER "testview_Recreate_upd"
    AFTER UPDATE OF col1
    ON public."testview_Recreate"
    FOR EACH STATEMENT
    EXECUTE FUNCTION public.testview_recreate_ins();


CREATE OR REPLACE TRIGGER "testview_Recreate_upd2"
    AFTER UPDATE OF col1, col2
    ON public."testview_Recreate"
    FOR EACH STATEMENT
    EXECUTE FUNCTION public.testview_recreate_ins();