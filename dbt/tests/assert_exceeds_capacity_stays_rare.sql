{{ config(severity='warn') }}
-- Alerte si plus de 5 % des états d'une heure déclarent plus de vélos et de bornettes que la capacité.
select hour_start, share_exceeds_capacity
from {{ ref('dq_status_hourly') }}
where share_exceeds_capacity > 0.05
