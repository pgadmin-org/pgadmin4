{### Attach the target to port for debugging ###}
{% if port is not none %}
SELECT * FROM pldbg_attach_to_port({{port}}::int)
{% endif %}