-- Column: testschema.table_virtual_generated.col_virtual

-- ALTER TABLE IF EXISTS testschema.table_virtual_generated DROP COLUMN IF EXISTS col_virtual;

ALTER TABLE IF EXISTS testschema.table_virtual_generated
    ADD COLUMN col_virtual bigint GENERATED ALWAYS AS (((1 + 2) + 3)) VIRTUAL;

COMMENT ON COLUMN testschema.table_virtual_generated.col_virtual
    IS 'Comment for create';
