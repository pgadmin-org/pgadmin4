ALTER TABLE IF EXISTS testschema.tableforconenf
    ADD CONSTRAINT "Chk_enf" CHECK (col1 > 5);
