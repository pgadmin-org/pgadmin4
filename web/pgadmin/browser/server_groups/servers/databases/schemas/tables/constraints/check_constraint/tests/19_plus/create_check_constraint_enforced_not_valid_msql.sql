ALTER TABLE IF EXISTS testschema.tableforconenf
    ADD CONSTRAINT "Chk_enf_nv" CHECK (col1 > 10)
    NOT VALID;
