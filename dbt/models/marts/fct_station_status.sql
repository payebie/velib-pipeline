{{
    config(
        materialized='incremental',
        full_refresh=var('allow_full_refresh', false),
        incremental_strategy='delete+insert',
        unique_key=['station_id', 'feed_updated_at'],
        indexes=[
            {'columns': ['station_id', 'feed_updated_at'], 'unique': true},
            {'columns': ['feed_updated_at']},
        ],
    )
}}

-- État de chaque station à chaque flux reçu, avec la capacité valable à cet instant
-- (jointure sur l'historique des versions) et des indicateurs prêts à agréger.

with status as (

    select * from {{ ref('stg_velib__station_status') }}
    {% if is_incremental() %}
    where {{ loaded_since_last_run('loaded_at') }}
    {% endif %}

),

versions as (

    select * from {{ ref('int_velib__station_versions') }}

),

joined as (

    select
        s.*,
        v.station_id is not null                                as is_known_station,
        v.version_no                                            as station_version_no,
        v.capacity
    from status as s
    left join versions as v
        on v.station_id = s.station_id
       and s.feed_updated_at >= v.effective_from
       and (v.valid_to is null or s.feed_updated_at < v.valid_to)

)

select
    station_id,
    station_code,
    feed_updated_at,
    (feed_updated_at at time zone '{{ var("local_timezone") }}')            as feed_updated_at_local,
    last_reported_at,
    round(extract(epoch from (feed_updated_at - last_reported_at)) / 60.0, 1) as report_age_minutes,
    bikes_available,
    mechanical_available,
    ebike_available,
    docks_available,
    capacity,
    station_version_no,
    is_known_station,
    is_installed,
    is_renting,
    is_returning,
    (is_installed and is_renting and is_returning)                          as is_operational,
    (is_installed and is_renting and is_returning and bikes_available = 0)  as is_empty,
    (is_installed and is_renting and is_returning and docks_available = 0)  as is_full,
    (is_installed and feed_updated_at - last_reported_at
        > interval '{{ var("stale_after_minutes") }} minutes')             as is_stale,
    (bikes_available + docks_available > capacity)                          as exceeds_capacity,
    round(bikes_available::numeric / nullif(capacity, 0), 3)                as fill_rate,
    loaded_at
from joined
