-- Caractéristiques des stations telles que publiées dans chaque version du flux
-- (grain : station_id, feed_updated_at). Seules les versions dont le contenu a changé sont chargées.

with snapshots as (

    select snapshot_id, feed_updated_at, payload
    from {{ source('velib_raw', 'gbfs_snapshots') }}
    where feed = 'station_information'

),

stations as (

    select s.snapshot_id, s.feed_updated_at, st.value as station
    from snapshots as s
    cross join lateral jsonb_array_elements(s.payload -> 'data' -> 'stations') as st(value)
    where st.value ? 'station_id'

)

select distinct on (station_id, feed_updated_at)
    (station ->> 'station_id')::bigint      as station_id,
    station ->> 'stationCode'               as station_code,
    station ->> 'name'                      as station_name,
    (station ->> 'lat')::numeric(9, 6)      as latitude,
    (station ->> 'lon')::numeric(9, 6)      as longitude,
    (station ->> 'capacity')::int           as capacity,
    feed_updated_at,
    snapshot_id
from stations
order by station_id, feed_updated_at, snapshot_id
