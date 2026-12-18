-- Une ligne par station : comportement sur toute la période collectée (part du temps vide ou
-- pleine, vélos moyens) et heure de la journée où elle est le plus souvent vide.

with hourly as (

    select * from {{ ref('fct_station_hourly') }}
    where operational_snapshot_count > 0

),

period as (

    select
        station_id,
        sum(operational_snapshot_count)                                                       as operational_snapshots,
        round(sum(share_empty * operational_snapshot_count) / sum(operational_snapshot_count), 3) as share_empty,
        round(sum(share_full * operational_snapshot_count) / sum(operational_snapshot_count), 3)  as share_full,
        round(sum(avg_bikes_available * operational_snapshot_count) / sum(operational_snapshot_count), 1) as avg_bikes_available,
        round(sum(avg_ebike_available * operational_snapshot_count) / sum(operational_snapshot_count), 1) as avg_ebike_available
    from hourly
    group by station_id

),

worst_hour as (

    select distinct on (station_id)
        station_id,
        local_hour      as most_often_empty_hour,
        share_empty     as most_often_empty_hour_share
    from {{ ref('mart_station_daily_profile') }}
    where not is_weekend and share_empty > 0
    order by station_id, share_empty desc, local_hour

)

select
    d.station_id,
    d.station_code,
    d.station_name,
    d.latitude,
    d.longitude,
    d.capacity,
    d.is_active,
    p.operational_snapshots,
    p.share_empty,
    p.share_full,
    p.avg_bikes_available,
    p.avg_ebike_available,
    w.most_often_empty_hour,
    w.most_often_empty_hour_share
from {{ ref('dim_stations') }} as d
left join period as p using (station_id)
left join worst_hour as w using (station_id)
