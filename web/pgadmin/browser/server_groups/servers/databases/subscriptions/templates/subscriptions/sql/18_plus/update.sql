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
{###  Alter publication of subscription ###}
{###  The refresh, if asked for, is run on its own afterwards from ###}
{###  refresh_publication.sql, as it cannot run in a transaction block ###}
{% if data.pub %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    SET PUBLICATION {% for pub in data.pub %}{% if loop.index != 1 %},{% endif %}{{ conn|qtIdent(pub) }}{% endfor %} WITH (refresh = false);

{% endif %}
{###  Alter subscription connection info ###}
{% if data.host or data.port or data.username or data.db or data.connect_timeout or data.passfile or data.sslmode or data.sslcompression or data.sslcert or data.sslkey or data.sslrootcert or data.sslcrl %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    CONNECTION 'host={{ o_data.host}} port={{ o_data.port }} user={{ o_data.username }} dbname={{ o_data.db }} connect_timeout={{ o_data.connect_timeout }} {% if data.passfile %} passfile={{ o_data.passfile }}{% endif %} sslmode={{ o_data.sslmode }}{% if data.sslcompression %} sslcompression={{ data.sslcompression }}{% endif %}{% if data.sslcert %} sslcert={{ data.sslcert }}{% endif %}{% if data.sslkey %} sslkey={{ data.sslkey }}{% endif %}{% if data.sslrootcert %} sslrootcert={{ data.sslrootcert }}{% endif %}{% if data.sslcrl %} sslcrl={{ data.sslcrl }}{% endif %}';
{% endif %}
{###  Alter subscription name ###}
{% if data.name and data.name != o_data.name %}
ALTER SUBSCRIPTION {{ conn|qtIdent(o_data.name) }}
    RENAME TO {{ conn|qtIdent(data.name) }};

{% endif %}
