{###  Precedes the DROP COLUMN and ADD COLUMN the table's update SQL uses for a change to a generated column that PostgreSQL cannot make in place (#11054) ###}
-- WARNING:
{% if data.attgenerated and o_data.attgenerated and data.attgenerated != o_data.attgenerated %}
-- PostgreSQL cannot change whether a generated column is stored or virtual,
{% else %}
-- PostgreSQL before version 17 cannot change a generated column's expression,
{% endif %}
-- so the {{o_data.name}} column is dropped and added again below. Indexes,
-- constraints and statistics that use the column are dropped with it, and
-- the DROP COLUMN fails if a view or another object depends on it.
