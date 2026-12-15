-- Index: Idx3_$%{}[]()&*^!@"'`\/#

-- DROP INDEX IF EXISTS public."Idx3_$%{}[]()&*^!@""'`\/#";

CREATE UNIQUE INDEX IF NOT EXISTS "Idx3_$%{}[]()&*^!@""'`\/#"
    ON public.test_table_for_indexes USING btree
    (id ASC NULLS LAST, lower(name) COLLATE pg_catalog."POSIX" text_pattern_ops ASC NULLS LAST)
    INCLUDE(name, id)
    WITH (fillfactor='10')

    WHERE id < 100;

ALTER INDEX public."Idx3_$%{}[]()&*^!@""'`\/#"
    ALTER COLUMN 2 SET STATISTICS 1000;
COMMENT ON INDEX public."Idx3_$%{}[]()&*^!@""'`\/#"
    IS 'Test Comment';
