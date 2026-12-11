{###  Change a generated column's expression in place (PostgreSQL 17+). The table's update SQL decides this, and drops and adds the column again where PostgreSQL cannot (#11054). ###}
ALTER TABLE IF EXISTS {{conn|qtIdent(data.schema, data.table)}}
    ALTER COLUMN {% if data.name %}{{conn|qtTypeIdent(data.name)}}{% else %}{{conn|qtTypeIdent(o_data.name)}}{% endif %} SET EXPRESSION AS ({{data.genexpr}});
