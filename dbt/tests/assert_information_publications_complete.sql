{{ config(severity='warn') }}
-- Alerte si une publication des dernières 24 heures omet un attribut pour une station.
-- (Les omissions plus anciennes restent visibles dans monitoring.dq_information_publications.)
select *
from {{ ref('dq_information_publications') }}
where published_at > now() - interval '24 hours'
  and missing_station_code + missing_station_name + missing_capacity + missing_coordinates > 0
