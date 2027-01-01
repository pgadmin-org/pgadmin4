DROP VIEW public."testview TO recreate";

CREATE OR REPLACE VIEW public."testview TO recreate"
    AS
    SELECT col1 FROM test_view_recreate_table;

ALTER TABLE public."testview TO recreate"
    OWNER TO <OWNER>;

CREATE RULE testview_to_del AS
    ON DELETE TO public."testview TO recreate" DO INSTEAD NOTHING;