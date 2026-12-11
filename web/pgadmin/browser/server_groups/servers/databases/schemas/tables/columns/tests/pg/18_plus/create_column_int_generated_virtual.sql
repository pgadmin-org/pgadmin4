-- Column: testschema."table_3_$%{}[]()&*^!@""'`\/#".col_virtual

-- ALTER TABLE IF EXISTS testschema."table_3_$%{}[]()&*^!@""'`\/#" DROP COLUMN IF EXISTS col_virtual;

ALTER TABLE IF EXISTS testschema."table_3_$%{}[]()&*^!@""'`\/#"
    ADD COLUMN col_virtual bigint GENERATED ALWAYS AS (((1 + 2) + 3)) VIRTUAL;

COMMENT ON COLUMN testschema."table_3_$%{}[]()&*^!@""'`\/#".col_virtual
    IS 'Comment for create';
