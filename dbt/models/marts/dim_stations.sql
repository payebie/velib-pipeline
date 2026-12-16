-- Une ligne par station publiée au moins une fois dans le flux des caractéristiques :
-- attributs de la dernière version connue, statut actif ou retiré, nombre de versions.

with versions as (

    select * from {{ ref('int_velib__station_versions') }}

),

latest as (

    select distinct on (station_id) *
    from versions
    order by station_id, version_no desc

),

history as (

    select
        station_id,
        min(valid_from)     as first_published_at,
        count(*)            as version_count
    from versions
    group by station_id

)

select
    l.station_id,
    l.station_code,
    l.station_name,
    l.latitude,
    l.longitude,
    l.capacity,
    l.is_current                    as is_active,
    l.valid_to                      as removed_at,
    h.first_published_at,
    l.valid_from                    as current_version_since,
    h.version_count
from latest as l
join history as h using (station_id)
