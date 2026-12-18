-- Une ligne par station connue : caractéristiques, état au dernier relevé et heure de semaine où
-- elle est le plus souvent vide. Vue lue par le rapport Power BI.

with latest as (

    select *
    from {{ ref('fct_station_status') }}
    where feed_updated_at = (select max(feed_updated_at) from {{ ref('fct_station_status') }})

)

select
    d.station_id,
    d.station_code,
    d.station_name,
    d.latitude,
    d.longitude,
    d.capacity,
    d.is_active,
    s.feed_updated_at_local,
    s.bikes_available,
    s.mechanical_available,
    s.ebike_available,
    s.docks_available,
    case
        when s.station_id is null then 'unknown'
        when not s.is_operational then 'closed'
        when s.is_empty then 'empty'
        when s.is_full then 'full'
        else 'ok'
    end                                   as current_state,
    coalesce(s.is_stale, false)           as is_stale,
    coalesce(s.exceeds_capacity, false)   as exceeds_capacity,
    m.most_often_empty_hour
from {{ ref('dim_stations') }} as d
left join latest as s using (station_id)
left join {{ ref('mart_station_summary') }} as m using (station_id)
