-- Vue d'ensemble du réseau heure par heure : vélos disponibles, part des vélos électriques,
-- stations vides ou pleines. Chaque flux est d'abord totalisé, puis les flux de l'heure sont moyennés.

with per_snapshot as (

    select
        feed_updated_at,
        min(feed_updated_at_local)                              as feed_updated_at_local,
        count(*)                                                as stations_reporting,
        count(*) filter (where is_operational)                  as stations_operational,
        sum(bikes_available) filter (where is_operational)      as bikes_available,
        sum(ebike_available) filter (where is_operational)      as ebike_available,
        sum(docks_available) filter (where is_operational)      as docks_available,
        count(*) filter (where is_empty)                        as stations_empty,
        count(*) filter (where is_full)                         as stations_full
    from {{ ref('fct_station_status') }}
    group by feed_updated_at

)

select
    date_trunc('hour', feed_updated_at)                                         as hour_start,
    date_trunc('hour', min(feed_updated_at_local))                              as hour_start_local,
    count(*)                                                                    as snapshot_count,
    round(avg(stations_reporting), 1)                                           as avg_stations_reporting,
    round(avg(stations_operational), 1)                                         as avg_stations_operational,
    round(avg(bikes_available), 1)                                              as avg_bikes_available,
    round(avg(ebike_available), 1)                                              as avg_ebike_available,
    round(sum(ebike_available)::numeric / nullif(sum(bikes_available), 0), 3)   as ebike_share,
    round(avg(docks_available), 1)                                              as avg_docks_available,
    round(avg(stations_empty), 1)                                               as avg_stations_empty,
    round(avg(stations_full), 1)                                                as avg_stations_full,
    round(avg(stations_empty::numeric / nullif(stations_operational, 0)), 3)    as share_stations_empty
from per_snapshot
group by date_trunc('hour', feed_updated_at)
