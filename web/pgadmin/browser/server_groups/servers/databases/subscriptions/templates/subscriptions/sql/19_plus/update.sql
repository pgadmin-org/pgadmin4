{#####################################################}
{## Change owner of subscription ##}
{#####################################################}
{% if data.subowner and data.subowner != o_data.subowner %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    OWNER TO {{ data.subowner }};

{% endif %}
{###  Disable subscription ###}
{% if data.enabled is defined and data.enabled != o_data.enabled %}
{% if not data.enabled %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }} DISABLE;
{% endif %}

{% endif %}
{###  Alter parameters of subscription ###}
{% set options = [] %}
{% if data.slot_name is defined and data.slot_name != o_data.slot_name %}{% set _ = options.append('slot_name = ' ~ data.slot_name) %}{% endif %}
{% if data.sync is defined and data.sync != o_data.sync %}{% set _ = options.append('synchronous_commit = ' ~ data.sync|qtLiteral(conn)) %}{% endif %}
{% if data.binary is defined and data.binary != o_data.binary %}{% set _ = options.append('binary = ' ~ data.binary|lower) %}{% endif %}
{% if data.streaming is defined and data.streaming != o_data.streaming %}{% set _ = options.append('streaming = ' ~ data.streaming|qtLiteral(conn)) %}{% endif %}
{% if data.disable_on_error is defined and data.disable_on_error != o_data.disable_on_error %}{% set _ = options.append('disable_on_error = ' ~ data.disable_on_error|lower) %}{% endif %}
{% if data.run_as_owner is defined and data.run_as_owner != o_data.run_as_owner %}{% set _ = options.append('run_as_owner = ' ~ data.run_as_owner|lower) %}{% endif %}
{% if data.password_required is defined and data.password_required != o_data.password_required %}{% set _ = options.append('password_required = ' ~ data.password_required|lower) %}{% endif %}
{% if data.origin is defined and data.origin != o_data.origin %}{% set _ = options.append('origin = ' ~ data.origin|qtLiteral(conn)) %}{% endif %}
{% if data.failover is defined and data.failover != o_data.failover %}{% set _ = options.append('failover = ' ~ data.failover|lower) %}{% endif %}
{% if data.two_phase is defined and data.two_phase != o_data.two_phase %}{% set _ = options.append('two_phase = ' ~ data.two_phase|lower) %}{% endif %}
{% if data.retain_dead_tuples is defined and data.retain_dead_tuples != o_data.retain_dead_tuples %}{% set _ = options.append('retain_dead_tuples = ' ~ data.retain_dead_tuples|lower) %}{% endif %}
{% if data.max_retention_duration is defined and data.max_retention_duration is not none and data.max_retention_duration|string != '' and data.max_retention_duration|int != o_data.max_retention_duration %}{% set _ = options.append('max_retention_duration = ' ~ data.max_retention_duration|int) %}{% endif %}
{% if data.wal_receiver_timeout is defined and data.wal_receiver_timeout is not none and data.wal_receiver_timeout|string != o_data.wal_receiver_timeout %}{% set _ = options.append('wal_receiver_timeout = ' ~ (data.wal_receiver_timeout|string if data.wal_receiver_timeout|string != '' else '-1')|qtLiteral(conn)) %}{% endif %}
{% if options %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    SET ({{ options|join(', ') }});

{% endif %}
{###  Enable subscription ###}
{% if data.enabled is defined and data.enabled != o_data.enabled %}
{% if data.enabled %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }} ENABLE;
{% endif %}

{% endif %}
{###  Refresh publication ###}
{% if data.refresh_pub %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    REFRESH PUBLICATION{% if not data.copy_data_after_refresh %} WITH (copy_data = false){% else %} WITH (copy_data = true){% endif %};

{% endif %}
{###  Alter publication of subscription ###}
{% if data.pub%}
{% if data.pub and not data.refresh_pub and not data.enabled %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    SET PUBLICATION {% for pub in data.pub %}{% if loop.index != 1 %},{% endif %}{{ conn|qtIdent(pub) }}{% endfor %} WITH (refresh = false);
{% else %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    SET PUBLICATION {% for pub in data.pub %}{% if loop.index != 1 %},{% endif %}{{ conn|qtIdent(pub) }}{% endfor %};
{% endif %}

{% endif %}
{###  Alter subscription foreign server ###}
{% if data.server and data.server != o_data.server %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    SERVER {{ conn|qtIdent(data.server) }};

{% endif %}
{###  Alter subscription connection info, unless a foreign server is in use ###}
{% set server = data.server if data.server is defined else o_data.server %}
{% if not server and (data.host or data.port or data.username or data.db or data.connect_timeout or data.passfile or data.sslmode or data.sslcompression or data.sslcert or data.sslkey or data.sslrootcert or data.sslcrl) %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    CONNECTION '{% if o_data.host %}host={{ o_data.host }}{% endif %}{% if o_data.port %} port={{ o_data.port }}{% endif %}{% if o_data.username %} user={{ o_data.username }}{% endif %}{% if o_data.db %} dbname={{ o_data.db }}{% endif %}{% if o_data.connect_timeout %} connect_timeout={{ o_data.connect_timeout }}{% endif %}{% if data.passfile %} passfile={{ o_data.passfile }}{% endif %}{% if o_data.sslmode %} sslmode={{ o_data.sslmode }}{% endif %}{% if data.sslcompression %} sslcompression={{ data.sslcompression }}{% endif %}{% if data.sslcert %} sslcert={{ data.sslcert }}{% endif %}{% if data.sslkey %} sslkey={{ data.sslkey }}{% endif %}{% if data.sslrootcert %} sslrootcert={{ data.sslrootcert }}{% endif %}{% if data.sslcrl %} sslcrl={{ data.sslcrl }}{% endif %}';
{% endif %}
{###  Refresh sequences ###}
{% if data.refresh_seq %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    REFRESH SEQUENCES;

{% endif %}
{###  Alter subscription name ###}
{% if data.name and data.name != o_data.name %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    RENAME TO {{ conn|qtIdent(data.name) }};

{% endif %}
