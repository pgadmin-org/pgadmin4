{% extends 'sqleditor/sql/17_plus/explain_plan.sql' %}
{% block additional_options %}{% if analyze and io -%}
  , IO true
{%- endif %}{% endblock %}
