{## Alter index to use cluster type ##}
{% if data.indisclustered %}
ALTER TABLE IF EXISTS {{conn|qtIdent(data.schema, data.table)}}
    CLUSTER ON {{conn|qtIdent(data.name)}};
{% endif %}
{## Alter column statistics ##}
{% if data.name and data.columns %}
{% for c in data.columns %}
{% if c.is_exp and c.statistics is defined and c.statistics is not none and c.statistics != '' and c.statistics|int >= 0 %}
ALTER INDEX {{conn|qtIdent(data.schema, data.name)}}
    ALTER COLUMN {{c.col_num|default(loop.index)}} SET STATISTICS {{c.statistics}};
{% endif %}
{% endfor %}
{% endif %}
{## Changes description ##}
{% if data.description is defined and data.description %}
COMMENT ON INDEX {{conn|qtIdent(data.schema, data.name)}}
    IS {{data.description|qtLiteral(conn)}};{% endif %}
