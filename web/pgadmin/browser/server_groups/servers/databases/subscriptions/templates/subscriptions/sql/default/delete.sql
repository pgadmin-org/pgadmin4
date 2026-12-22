{# ============= Get the subscription name using oid ============= #}
{% if subid %}
    SELECT subname FROM pg_catalog.pg_subscription WHERE oid = {{ subid|qtLiteral(conn) }}::oid;
{% endif %}
{# ============= Drop the language ============= #}
{% if subname %}
DROP SUBSCRIPTION IF EXISTS {{ conn|qtIdent(subname) }}{% if cascade %} CASCADE{% endif%};
{% endif %}
