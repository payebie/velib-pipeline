-- Contrôles de collecte heure par heure, avec l'heure locale pour les outils de restitution.

select
    hour_start,
    (hour_start at time zone '{{ var("local_timezone") }}')::timestamp   as hour_start_local,
    collection_runs,
    collection_runs_expected,
    station_rows,
    stale_installed_rows,
    exceeds_capacity_rows,
    unknown_station_rows
from {{ ref('dq_status_hourly') }}
