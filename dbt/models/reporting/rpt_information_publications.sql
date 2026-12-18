-- Publications du flux des caractéristiques, en heure locale, avec un indicateur de publication
-- incomplète (au moins un attribut manquant).

select
    published_at,
    (published_at at time zone '{{ var("local_timezone") }}')::timestamp   as published_at_local,
    stations,
    missing_station_code,
    missing_station_name,
    missing_capacity,
    missing_coordinates,
    missing_station_code + missing_station_name + missing_capacity + missing_coordinates > 0
                                                                          as is_incomplete
from {{ ref('dq_information_publications') }}
