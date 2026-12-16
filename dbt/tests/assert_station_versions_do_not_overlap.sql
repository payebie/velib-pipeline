-- Les périodes de validité successives d'une station ne se chevauchent pas.
select a.station_id, a.version_no, b.version_no as overlapping_version_no
from {{ ref('int_velib__station_versions') }} as a
join {{ ref('int_velib__station_versions') }} as b
  on a.station_id = b.station_id
 and a.version_no < b.version_no
 and coalesce(a.valid_to, 'infinity'::timestamptz) > b.valid_from
