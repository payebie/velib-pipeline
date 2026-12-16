{#- Nombre de vélos d'un type donné dans le détail GBFS 1.0 de Vélib' :
    num_bikes_available_types est une liste d'objets à une clé, [{"mechanical": 2}, {"ebike": 3}].
    Renvoie null si le détail est absent ou n'est pas une liste. -#}
{% macro gbfs_bike_type_count(station_json, bike_type) -%}
(
    select sum((e.value ->> '{{ bike_type }}')::int)
    from jsonb_array_elements(
        case when jsonb_typeof({{ station_json }} -> 'num_bikes_available_types') = 'array'
             then {{ station_json }} -> 'num_bikes_available_types'
             else '[]'::jsonb end
    ) as e(value)
    where e.value ? '{{ bike_type }}'
)
{%- endmacro %}

{#- Booléen GBFS : 0 / 1 en version 1.0, true / false à partir de la 2.0. -#}
{% macro gbfs_bool(station_json, field) -%}
(({{ station_json }} ->> '{{ field }}') in ('1', 'true'))
{%- endmacro %}

{#- Filtre incrémental sur la date de chargement, avec un recouvrement relu à chaque exécution.
    Les doublons créés par ce recouvrement sont remplacés grâce à la clé unique (delete+insert). -#}
{% macro loaded_since_last_run(column='loaded_at') -%}
{{ column }} > (
    select coalesce(max({{ column }}), '-infinity'::timestamptz)
           - interval '{{ var("incremental_lookback_minutes") }} minutes'
    from {{ this }}
)
{%- endmacro %}
