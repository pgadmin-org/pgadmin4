SELECT c.oid AS oid, c.pubname AS name,
pubinsert AS evnt_insert, pubupdate AS evnt_update, pubdelete AS evnt_delete, pubtruncate AS evnt_truncate,
puballtables AS all_table,
puballsequences AS all_sequences,
pubviaroot AS publish_via_partition_root,
CASE c.pubgencols WHEN 's' THEN 'stored' ELSE 'none' END AS publish_generated_columns,
pga.rolname AS pubowner FROM pg_catalog.pg_publication c
JOIN pg_catalog.pg_roles pga ON c.pubowner= pga.oid
{%  if pbid %}
    WHERE c.oid = {{ pbid }}
{% endif %}
