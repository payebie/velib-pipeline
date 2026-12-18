{{
    config(
        materialized='incremental',
        incremental_strategy='delete+insert',
        unique_key='feed_updated_at',
        indexes=[{'columns': ['feed_updated_at'], 'unique': true}],
    )
}}

-- Le réseau à chaque relevé : totaux des stations en service, stations vides et pleines.
-- Source des séries temporelles du tableau de bord et de mart_network_hourly.

select
    feed_updated_at,
    min(feed_updated_at_local)                                  as feed_updated_at_local,
    count(*)                                                    as stations_reporting,
    count(*) filter (where is_operational)                      as stations_operational,
    sum(bikes_available) filter (where is_operational)          as bikes_available,
    sum(mechanical_available) filter (where is_operational)     as mechanical_available,
    sum(ebike_available) filter (where is_operational)          as ebike_available,
    sum(docks_available) filter (where is_operational)          as docks_available,
    count(*) filter (where is_empty)                            as stations_empty,
    count(*) filter (where is_full)                             as stations_full,
    max(loaded_at)                                              as loaded_at
from {{ ref('fct_station_status') }}
{% if is_incremental() %}
where {{ loaded_since_last_run('loaded_at') }}
{% endif %}
group by feed_updated_at
