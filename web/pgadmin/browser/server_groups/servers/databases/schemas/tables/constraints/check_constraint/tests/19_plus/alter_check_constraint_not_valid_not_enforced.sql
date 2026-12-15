-- Constraint: Chk_enf_nv

-- ALTER TABLE IF EXISTS testschema.tableforconenf DROP CONSTRAINT IF EXISTS "Chk_enf_nv";

ALTER TABLE IF EXISTS testschema.tableforconenf
    ADD CONSTRAINT "Chk_enf_nv" CHECK (col1 > 10)
    NOT ENFORCED;
