{% set options = [] %}
{% if data.connect is defined %}{% set _ = options.append('connect = ' ~ data.connect|lower) %}{% endif %}
{% set _ = options.append('enabled = ' ~ data.enabled|lower) %}
{% if data.copy_data is defined %}{% set _ = options.append('copy_data = ' ~ data.copy_data|lower) %}{% endif %}
{% if data.create_slot is defined %}{% set _ = options.append('create_slot = ' ~ data.create_slot|lower) %}{% endif %}
{% if data.slot_name is defined and data.slot_name != '' %}{% set _ = options.append('slot_name = ' ~ data.slot_name) %}{% endif %}
{% if data.sync %}{% set _ = options.append('synchronous_commit = ' ~ data.sync|qtLiteral(conn)) %}{% endif %}
{% set _ = options.append('binary = ' ~ data.binary|lower) %}
{% set _ = options.append('streaming = ' ~ data.streaming|qtLiteral(conn)) %}
{% set _ = options.append('two_phase = ' ~ data.two_phase|lower) %}
{% set _ = options.append('disable_on_error = ' ~ data.disable_on_error|lower) %}
{% set _ = options.append('run_as_owner = ' ~ data.run_as_owner|lower) %}
{% set _ = options.append('password_required = ' ~ data.password_required|lower) %}
{% set _ = options.append('origin = ' ~ data.origin|qtLiteral(conn)) %}
{% set _ = options.append('failover = ' ~ data.failover|lower) %}
{% if data.retain_dead_tuples %}{% set _ = options.append('retain_dead_tuples = ' ~ data.retain_dead_tuples|lower) %}{% endif %}
{% if data.max_retention_duration is defined and data.max_retention_duration is not none and data.max_retention_duration|string not in ('', '0') %}{% set _ = options.append('max_retention_duration = ' ~ data.max_retention_duration|int) %}{% endif %}
{% if data.wal_receiver_timeout and data.wal_receiver_timeout|string != '-1' %}{% set _ = options.append('wal_receiver_timeout = ' ~ data.wal_receiver_timeout|string|qtLiteral(conn)) %}{% endif %}
{# The blank line below separates the statement from the header of the SQL tab. #}

CREATE SUBSCRIPTION {{ conn|qtIdent(data.name) }}
{% if data.server %}
    SERVER {{ conn|qtIdent(data.server) }}
{% elif data.host or data.port or data.username or data.password  or data.db or data.connect_timeout or data.passfile or data.sslmode or data.sslcompression or data.sslcert or data.sslkey or data.sslrootcert or data.sslcrl%}
    CONNECTION '{% if data.host %}host={{data.host}}{% endif %}{% if data.port %} port={{ data.port }}{% endif %}{% if data.username %} user={{ data.username }}{% endif %}{% if data.db %} dbname={{ data.db }}{% endif %}{% if data.connect_timeout %} connect_timeout={{ data.connect_timeout }}{% endif %}{% if data.passfile %} passfile={{ data.passfile }}{% endif %}{% if data.password %} {% if dummy %}password=xxxxxx{% else %}password={{ data.password}}{% endif %}{% endif %}{% if data.sslmode %} sslmode={{ data.sslmode }}{% endif %}{% if data.sslcompression %} sslcompression={{ data.sslcompression }}{% endif %}{% if data.sslcert %} sslcert={{ data.sslcert }}{% endif %}{% if data.sslkey %} sslkey={{ data.sslkey }}{% endif %}{% if data.sslrootcert %} sslrootcert={{ data.sslrootcert }}{% endif %}{% if data.sslcrl %} sslcrl={{ data.sslcrl }}{% endif %}'
{% endif %}
{% if data.pub %}
    PUBLICATION {% for pub in data.pub %}{% if loop.index != 1 %},{% endif %}{{ conn|qtIdent(pub) }}{% endfor %}
{% endif %}

    WITH ({{ options|join(', ') }});
