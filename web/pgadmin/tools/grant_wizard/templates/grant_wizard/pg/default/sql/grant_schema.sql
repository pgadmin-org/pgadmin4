{# ===== Grant Permissions on Schemas Selected ==== #}
{% import 'macros/schemas/privilege.macros' as PRIVILEGE %}
{% for obj in data.objects -%}
{% for priv in data.priv -%}
{% if obj.object_type == 'Schema' %}
{{ PRIVILEGE.SET(conn, 'SCHEMA', priv['grantee'], obj.name, priv['without_grant'], priv['with_grant'], '') }}
{% endif %}
{% endfor -%}
{% endfor -%}
