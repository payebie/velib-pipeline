-- Vue d'ensemble du réseau heure par heure : moyenne des relevés de l'heure.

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
from {{ ref('mart_network_snapshot') }}
group by date_trunc('hour', feed_updated_at)
