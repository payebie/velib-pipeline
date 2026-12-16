{#- Les schémas portent exactement le nom de leur couche (staging, intermediate, marts, monitoring),
    sans le préfixe du schéma cible ajouté par défaut par dbt. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}{{ target.schema }}{%- else -%}{{ custom_schema_name | trim }}{%- endif -%}
{%- endmacro %}
