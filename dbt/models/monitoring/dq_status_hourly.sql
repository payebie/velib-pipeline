-- Qualité des données heure par heure : complétude de la collecte et anomalies du flux.
-- Ces anomalies ne bloquent pas le pipeline ; elles sont mesurées ici et suivies dans le temps.

with per_hour as (

    select
        date_trunc('hour', feed_updated_at)                                 as hour_start,
        count(distinct feed_updated_at)                                     as snapshots_received,
        count(*)                                                            as station_rows,
        count(*) filter (where not is_known_station)                        as unknown_station_rows,
        count(*) filter (where exceeds_capacity)                            as exceeds_capacity_rows,
        count(*) filter (where is_stale)                                    as stale_installed_rows,
        count(*) filter (where mechanical_available + ebike_available
                               is distinct from bikes_available)            as bike_type_mismatch_rows
    from {{ ref('fct_station_status') }}
    group by date_trunc('hour', feed_updated_at)

)

select
    hour_start,
    snapshots_received,
    {{ var('expected_snapshots_per_hour') }}                                 as snapshots_expected,
    round(least(snapshots_received::numeric / {{ var('expected_snapshots_per_hour') }}, 1), 3)
                                                                            as collection_completeness,
    station_rows,
    unknown_station_rows,
    exceeds_capacity_rows,
    stale_installed_rows,
    bike_type_mismatch_rows,
    round(exceeds_capacity_rows::numeric / nullif(station_rows, 0), 4)      as share_exceeds_capacity,
    round(stale_installed_rows::numeric / nullif(station_rows, 0), 4)       as share_stale_installed
from per_hour
