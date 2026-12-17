{{
    config(
        materialized='incremental',
        full_refresh=var('allow_full_refresh', false),
        incremental_strategy='delete+insert',
        unique_key=['station_id', 'hour_start'],
        indexes=[{'columns': ['station_id', 'hour_start'], 'unique': true}, {'columns': ['hour_start']}],
    )
}}

-- Disponibilité de chaque station par heure. Les moyennes et les parts portent sur les flux où la
-- station était en service (installée, ouverte à la location et au retour).
-- En incrémental, la dernière heure déjà agrégée est recalculée : elle était peut-être incomplète.

with status as (

    select *
    from {{ ref('fct_station_status') }}
    {% if is_incremental() %}
    where feed_updated_at >= (
        select coalesce(max(hour_start), '-infinity'::timestamptz) from {{ this }}
    )
    {% endif %}

)

select
    station_id,
    date_trunc('hour', feed_updated_at)                                   as hour_start,
    date_trunc('hour', min(feed_updated_at_local))                        as hour_start_local,
    count(*)                                                              as snapshot_count,
    count(*) filter (where is_operational)                                as operational_snapshot_count,
    round(avg(bikes_available) filter (where is_operational), 2)          as avg_bikes_available,
    round(avg(mechanical_available) filter (where is_operational), 2)     as avg_mechanical_available,
    round(avg(ebike_available) filter (where is_operational), 2)          as avg_ebike_available,
    round(avg(docks_available) filter (where is_operational), 2)          as avg_docks_available,
    min(bikes_available) filter (where is_operational)                    as min_bikes_available,
    max(bikes_available) filter (where is_operational)                    as max_bikes_available,
    round(avg(is_empty::int) filter (where is_operational), 3)            as share_empty,
    round(avg(is_full::int) filter (where is_operational), 3)             as share_full,
    max(capacity)                                                         as capacity
from status
group by station_id, date_trunc('hour', feed_updated_at)
