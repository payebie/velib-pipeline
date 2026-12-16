-- Profil de journée type de chaque station : disponibilité moyenne par heure locale,
-- en séparant jours ouvrés et week-end. Utile une fois plusieurs jours collectés.

with hourly as (

    select
        *,
        extract(isodow from hour_start_local) in (6, 7)     as is_weekend,
        extract(hour from hour_start_local)::int            as local_hour
    from {{ ref('fct_station_hourly') }}
    where operational_snapshot_count > 0

)

select
    station_id,
    is_weekend,
    local_hour,
    count(distinct hour_start_local::date)                  as days_observed,
    round(avg(avg_bikes_available), 2)                      as avg_bikes_available,
    round(avg(avg_ebike_available), 2)                      as avg_ebike_available,
    round(avg(share_empty), 3)                              as share_empty,
    round(avg(share_full), 3)                               as share_full
from hourly
group by station_id, is_weekend, local_hour
