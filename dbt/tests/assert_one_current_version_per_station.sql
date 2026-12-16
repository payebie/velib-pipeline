-- Chaque station a au plus une version en cours dans l'historique.
select station_id, count(*) as current_versions
from {{ ref('int_velib__station_versions') }}
where is_current
group by station_id
having count(*) > 1
