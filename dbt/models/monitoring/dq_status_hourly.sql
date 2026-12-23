-- Qualité des données heure par heure : complétude de la collecte et anomalies du flux.
-- Ces anomalies ne bloquent pas le pipeline ; elles sont mesurées ici et suivies dans le temps.
--
-- La complétude compte les collectes par heure de chargement : l'horodatage publié par le flux
-- peut avoir une minute de retard, et une collecte de 12:00 porter un flux de 11:59.
-- Une heure sans aucune collecte n'a de ligne dans aucune des deux sources : la série d'heures
-- entre la première et la dernière collecte la fait apparaître avec zéro collecte, sans quoi
-- une panne complète sortirait du calcul au lieu de faire baisser la complétude.

with anomalies as (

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

),

collection_by_hour as (

    select date_trunc('hour', loaded_at) as hour_start, count(distinct loaded_at) as collection_runs
    from {{ ref('stg_velib__station_status') }}
    group by date_trunc('hour', loaded_at)

),

collection as (

    select h.hour_start, coalesce(c.collection_runs, 0) as collection_runs
    from (select min(hour_start) as first_hour, max(hour_start) as last_hour from collection_by_hour) as b
    cross join lateral generate_series(b.first_hour, b.last_hour, interval '1 hour') as h(hour_start)
    left join collection_by_hour as c using (hour_start)

)

select
    hour_start,
    coalesce(c.collection_runs, 0)                                          as collection_runs,
    {{ var('expected_snapshots_per_hour') }}                                 as collection_runs_expected,
    round(least(coalesce(c.collection_runs, 0)::numeric
                / {{ var('expected_snapshots_per_hour') }}, 1), 3)          as collection_completeness,
    coalesce(a.snapshots_received, 0)                                       as snapshots_received,
    coalesce(a.station_rows, 0)                                             as station_rows,
    coalesce(a.unknown_station_rows, 0)                                     as unknown_station_rows,
    coalesce(a.exceeds_capacity_rows, 0)                                    as exceeds_capacity_rows,
    coalesce(a.stale_installed_rows, 0)                                     as stale_installed_rows,
    coalesce(a.bike_type_mismatch_rows, 0)                                  as bike_type_mismatch_rows,
    round(a.exceeds_capacity_rows::numeric / nullif(a.station_rows, 0), 4)  as share_exceeds_capacity,
    round(a.stale_installed_rows::numeric / nullif(a.station_rows, 0), 4)   as share_stale_installed
from anomalies as a
full join collection as c using (hour_start)
