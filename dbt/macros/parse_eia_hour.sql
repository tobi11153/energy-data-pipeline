{% macro parse_eia_hour(column_name) -%}
    {%- if target.type == 'snowflake' -%}
        to_timestamp_ntz({{ column_name }}, 'YYYY-MM-DD"T"HH24')
    {%- else -%}
        strptime({{ column_name }}, '%Y-%m-%dT%H')
    {%- endif -%}
{%- endmacro %}

