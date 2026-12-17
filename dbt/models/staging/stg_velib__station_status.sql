{{
    config(
        materialized='incremental',
        full_refresh=var('allow_full_refresh', false),
        incremental_strategy='delete+insert',
        unique_key=['station_id', 'feed_updated_at'],
        indexes=[
            {'columns': ['station_id', 'feed_updated_at'], 'unique': true},
            {'columns': ['loaded_at']},
        ],
    )
}}

-- Une ligne par station et par flux d'état reçu (grain : station_id, feed_updated_at).

with snapshots as (

    select snapshot_id, feed_updated_at, loaded_at, payload
    from {{ source('velib_raw', 'gbfs_snapshots') }}
    where feed = 'station_status'
    {% if is_incremental() %}
      and {{ loaded_since_last_run('loaded_at') }}
    {% endif %}

),

stations as (

    select
        s.snapshot_id,
        s.feed_updated_at,
        s.loaded_at,
        st.value as station
    from snapshots as s
    cross join lateral jsonb_array_elements(s.payload -> 'data' -> 'stations') as st(value)
    where st.value ? 'station_id'

),

parsed as (

    select
        (station ->> 'station_id')::bigint                                  as station_id,
        station ->> 'stationCode'                                           as station_code,
        feed_updated_at,
        to_timestamp(nullif(station ->> 'last_reported', '')::bigint)       as last_reported_at,
        (station ->> 'num_bikes_available')::int                            as bikes_available,
        {{ gbfs_bike_type_count('station', 'mechanical') }}                 as mechanical_available,
        {{ gbfs_bike_type_count('station', 'ebike') }}                      as ebike_available,
        (station ->> 'num_docks_available')::int                            as docks_available,
        {{ gbfs_bool('station', 'is_installed') }}                          as is_installed,
        {{ gbfs_bool('station', 'is_renting') }}                            as is_renting,
        {{ gbfs_bool('station', 'is_returning') }}                          as is_returning,
        snapshot_id,
        loaded_at,
        row_number() over (
            partition by (station ->> 'station_id')::bigint, feed_updated_at
            order by snapshot_id
        )                                                                   as occurrence

    from stations

)

select
    station_id, station_code, feed_updated_at, last_reported_at,
    bikes_available, mechanical_available, ebike_available, docks_available,
    is_installed, is_renting, is_returning,
    snapshot_id, loaded_at
from parsed
-- Une station publiée deux fois dans le même flux n'est comptée qu'une fois.
where occurrence = 1
