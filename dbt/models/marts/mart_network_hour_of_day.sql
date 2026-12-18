-- Le réseau « habituel » : moyenne par heure locale sur tous les jours observés, jours ouvrés et
-- week-end séparés. Sert de référence pour comparer l'heure en cours.

select
    extract(isodow from hour_start_local) in (6, 7)     as is_weekend,
    extract(hour from hour_start_local)::int            as local_hour,
    count(distinct hour_start_local::date)              as days_observed,
    round(avg(avg_bikes_available), 1)                  as avg_bikes_available,
    round(avg(avg_ebike_available), 1)                  as avg_ebike_available,
    round(avg(avg_stations_empty), 1)                   as avg_stations_empty,
    round(avg(avg_stations_full), 1)                    as avg_stations_full
from {{ ref('mart_network_hourly') }}
where snapshot_count >= 6   -- heures assez couvertes pour servir de référence
group by 1, 2
