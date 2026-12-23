-- Chaque heure entre la première et la dernière collecte figure dans le suivi de la qualité,
-- même sans aucune collecte : une panne doit faire baisser la complétude, pas disparaître du calcul.
with bounds as (

    select min(hour_start) as first_hour, max(hour_start) as last_hour
    from {{ ref('dq_status_hourly') }}
    where collection_runs > 0

)

select h.hour_start
from bounds
cross join lateral generate_series(bounds.first_hour, bounds.last_hour, interval '1 hour') as h(hour_start)
left join {{ ref('dq_status_hourly') }} as q on q.hour_start = h.hour_start
where q.hour_start is null
