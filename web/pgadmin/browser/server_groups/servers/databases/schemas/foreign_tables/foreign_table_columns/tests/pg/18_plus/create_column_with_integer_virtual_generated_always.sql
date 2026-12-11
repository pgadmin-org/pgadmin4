-- Column: public."foreign_table_2_$%{}[]()&*^!@""'`\/#".col_virtual

-- ALTER FOREIGN TABLE IF EXISTS public."foreign_table_2_$%{}[]()&*^!@""'`\/#" DROP COLUMN IF EXISTS col_virtual;

ALTER FOREIGN TABLE IF EXISTS public."foreign_table_2_$%{}[]()&*^!@""'`\/#"
    ADD COLUMN col_virtual bigint GENERATED ALWAYS AS ((1000 + 1)) VIRTUAL;

COMMENT ON COLUMN public."foreign_table_2_$%{}[]()&*^!@""'`\/#".col_virtual
    IS 'test comment';
