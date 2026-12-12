-- Constraint: Chk_enf

-- ALTER TABLE IF EXISTS testschema.tableforconenf DROP CONSTRAINT IF EXISTS "Chk_enf";

ALTER TABLE IF EXISTS testschema.tableforconenf
    ADD CONSTRAINT "Chk_enf" CHECK (col1 > 5)
    NOT ENFORCED;
