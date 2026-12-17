-- Contrôle de chaque version publiée du flux des caractéristiques : nombre de stations et
-- attributs manquants. Un attribut manquant ne crée pas de version dans l'historique des
-- stations (il garde sa dernière valeur connue), mais l'omission est mesurée ici.

select
    feed_updated_at                                                          as published_at,
    count(*)                                                                 as stations,
    count(*) filter (where station_code is null)                             as missing_station_code,
    count(*) filter (where station_name is null)                             as missing_station_name,
    count(*) filter (where capacity is null)                                 as missing_capacity,
    count(*) filter (where latitude is null or longitude is null)            as missing_coordinates
from {{ ref('stg_velib__station_information') }}
group by feed_updated_at
