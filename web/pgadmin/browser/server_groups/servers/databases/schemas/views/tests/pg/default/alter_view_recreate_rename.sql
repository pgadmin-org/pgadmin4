-- View: public.testview_Recreate_renamed

-- DROP VIEW public."testview_Recreate_renamed";

CREATE OR REPLACE VIEW public."testview_Recreate_renamed"
 AS
 SELECT test_view_recreate_table.col1::bigint AS col1,
    test_view_recreate_table.col2
   FROM test_view_recreate_table;

ALTER TABLE public."testview_Recreate_renamed"
    OWNER TO <OWNER>;
COMMENT ON VIEW public."testview_Recreate_renamed"
    IS 'view comment';


-- Rule: "testview_Recreate_del" ON public."testview_Recreate_renamed"

-- DROP Rule IF EXISTS "testview_Recreate_del" ON public."testview_Recreate_renamed";

CREATE RULE "testview_Recreate_del" AS
    ON DELETE TO public."testview_Recreate_renamed"
    DO INSTEAD NOTHING;

COMMENT ON RULE "testview_Recreate_del" ON public."testview_Recreate_renamed" IS 'rule comment';
CREATE OR REPLACE TRIGGER "testview_Recreate_ins"
    INSTEAD OF INSERT
    ON public."testview_Recreate_renamed"
    FOR EACH ROW
    EXECUTE FUNCTION public.testview_recreate_ins();

COMMENT ON TRIGGER "testview_Recreate_ins" ON public."testview_Recreate_renamed"
    IS 'trigger comment';

CREATE OR REPLACE TRIGGER "testview_Recreate_upd"
    AFTER UPDATE OF col1
    ON public."testview_Recreate_renamed"
    FOR EACH STATEMENT
    EXECUTE FUNCTION public.testview_recreate_ins();


CREATE OR REPLACE TRIGGER "testview_Recreate_upd2"
    AFTER UPDATE OF col1, col2
    ON public."testview_Recreate_renamed"
    FOR EACH STATEMENT
    EXECUTE FUNCTION public.testview_recreate_ins();