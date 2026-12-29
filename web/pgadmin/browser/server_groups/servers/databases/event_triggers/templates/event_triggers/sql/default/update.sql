{% import 'macros/security.macros' as SECLABEL %}
{% if data %}
{% set recreate = (data.eventfunname and data.eventfunname != o_data.eventfunname) or
  (data.eventname and data.eventname != o_data.eventname) or
  (data.when is defined and (data.when or '') != (o_data.when or '')) %}
{% if recreate %}
-- WARNING:
-- We have found the difference in either of Trigger Function, Event or WHEN
-- so we need to drop the existing event trigger first and re-create it.
DROP EVENT TRIGGER IF EXISTS {{ conn|qtIdent(o_data.name) }};

CREATE EVENT TRIGGER {{ conn|qtIdent(data.name) if data.name else conn|qtIdent(o_data.name) }} ON {{ data.eventname if data.eventname else o_data.eventname }}
{% set when = data.when if data.when is defined else o_data.when %}
{% if when %}
    WHEN TAG IN ({{ when }})
{% endif %}
    EXECUTE FUNCTION {{ data.eventfunname if data.eventfunname else o_data.eventfunname }}();

ALTER EVENT TRIGGER {{ conn|qtIdent(data.name) }}
    OWNER TO {{ conn|qtIdent(o_data.eventowner) }};
{% else %}

{% if data.name and data.name != o_data.name %}
ALTER EVENT TRIGGER {{ conn|qtIdent(o_data.name) }}
    RENAME TO {{ conn|qtIdent(data.name) }};
{% endif %}
{% endif %}

{# A re-created trigger has no comment or security labels and is enabled, so
   restore them. Changes to the labels are applied on top below. #}
{% set comment = data.comment if data.comment is defined else o_data.comment %}
{% if (data.comment is defined and data.comment != o_data.comment) or (recreate and comment) %}
COMMENT ON EVENT TRIGGER {{ conn|qtIdent(data.name) }}
    IS {{ comment|qtLiteral(conn) }};
{% endif %}

{% set enabled = data.enabled or o_data.enabled %}
{% if enabled != o_data.enabled or (recreate and enabled != "O") %}
ALTER EVENT TRIGGER {{ conn|qtIdent(data.name) }}
{% if enabled == "O" %}
    ENABLE;
{% elif enabled == "D" %}
   DISABLE;
{% elif enabled == "R" %}
    ENABLE REPLICA;
{% elif enabled == "A" %}
    ENABLE ALWAYS;
{% endif %}
{% endif %}
{% endif %}

{% if recreate %}
{% for r in o_data.seclabels %}

{{ SECLABEL.APPLY(conn, 'EVENT TRIGGER', data.name, r.provider, r.label) }}
{% endfor %}
{% endif %}
{% if data.seclabels and
	data.seclabels|length > 0
%}{% set seclabels = data.seclabels %}
{% if 'deleted' in seclabels and seclabels.deleted|length > 0 %}

{% for r in seclabels.deleted %}
{{ SECLABEL.DROP(conn, 'EVENT TRIGGER', data.name, r.provider) }}
{% endfor %}
{% endif %}
{% if 'added' in seclabels and seclabels.added|length > 0 %}

{% for r in seclabels.added %}
{{ SECLABEL.APPLY(conn, 'EVENT TRIGGER', data.name, r.provider, r.label) }}
{% endfor %}
{% endif %}
{% if 'changed' in seclabels and seclabels.changed|length > 0 %}

{% for r in seclabels.changed %}
{{ SECLABEL.APPLY(conn, 'EVENT TRIGGER', data.name, r.provider, r.label) }}
{% endfor %}
{% endif %}
{% endif %}

{% if data.eventowner and data.eventowner != o_data.eventowner %}
ALTER EVENT TRIGGER {{ conn|qtIdent(data.name) }}
    OWNER TO {{data.eventowner}};
{% endif %}
