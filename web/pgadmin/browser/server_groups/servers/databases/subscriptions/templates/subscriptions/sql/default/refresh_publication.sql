{% if data.refresh_pub %}
ALTER SUBSCRIPTION {{ conn|qtIdent(data.name) }}
    REFRESH PUBLICATION WITH (copy_data = {{ 'true' if data.copy_data_after_refresh else 'false' }});
{% endif %}
