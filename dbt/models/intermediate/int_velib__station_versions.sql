{{ config(indexes=[{'columns': ['station_id', 'effective_from']}]) }}

-- Historique des caractéristiques de chaque station (dimension à évolution lente, type 2),
-- reconstruit à partir de toutes les versions du flux conservées dans la couche raw.
--
-- Une nouvelle version commence quand un attribut change (nom, code, position, capacité),
-- ou quand une station réapparaît après avoir été retirée du flux. Un attribut absent d'une
-- publication ne compte pas comme un changement. Une version se termine à la
-- publication suivante qui la modifie ou qui ne contient plus la station.
--
-- Pourquoi un modèle plutôt qu'un snapshot dbt : le flux brut est conservé en entier, donc
-- l'historique peut être recalculé à tout moment, et les dates de validité sont celles de la
-- publication du flux, pas celles de l'exécution de dbt.

with grouped as (

    -- Un attribut absent d'une publication garde sa dernière valeur connue : une omission
    -- passagère du flux n'est pas une modification de la station. Constaté le 17 décembre 2026,
    -- deux publications sans stationCode pour toutes les stations, corrigées 5 minutes plus tard.
    -- (Chaque compteur avance à chaque valeur non nulle : il délimite les groupes à recopier.)
    select
        *,
        count(station_code) over w  as station_code_grp,
        count(station_name) over w  as station_name_grp,
        count(latitude) over w      as latitude_grp,
        count(longitude) over w     as longitude_grp,
        count(capacity) over w      as capacity_grp
    from {{ ref('stg_velib__station_information') }}
    window w as (partition by station_id order by feed_updated_at)

),

filled as (

    select
        station_id,
        feed_updated_at,
        first_value(station_code) over (partition by station_id, station_code_grp order by feed_updated_at) as station_code,
        first_value(station_name) over (partition by station_id, station_name_grp order by feed_updated_at) as station_name,
        first_value(latitude) over (partition by station_id, latitude_grp order by feed_updated_at)         as latitude,
        first_value(longitude) over (partition by station_id, longitude_grp order by feed_updated_at)       as longitude,
        first_value(capacity) over (partition by station_id, capacity_grp order by feed_updated_at)         as capacity
    from grouped

),

published as (

    select
        *,
        md5(concat_ws('|', station_code, station_name, latitude, longitude, capacity)) as attributes_hash
    from filled

),

publications as (

    select feed_updated_at, row_number() over (order by feed_updated_at) as publication_no
    from (select distinct feed_updated_at from published) as p

),

flagged as (

    select
        p.*,
        pub.publication_no,
        case
            when lag(p.attributes_hash) over w is distinct from p.attributes_hash then 1
            when lag(pub.publication_no) over w <> pub.publication_no - 1 then 1
            else 0
        end as starts_version
    from published as p
    join publications as pub using (feed_updated_at)
    window w as (partition by p.station_id order by pub.publication_no)

),

numbered as (

    select *, sum(starts_version) over (partition by station_id order by publication_no) as version_no
    from flagged

),

versions as (

    select
        station_id,
        version_no::int                as version_no,
        min(station_code)              as station_code,
        min(station_name)              as station_name,
        min(latitude)                  as latitude,
        min(longitude)                 as longitude,
        min(capacity)                  as capacity,
        min(publication_no)            as first_publication_no,
        max(publication_no)            as last_publication_no
    from numbered
    group by station_id, version_no

)

select
    v.station_id,
    v.version_no,
    v.station_code,
    v.station_name,
    v.latitude,
    v.longitude,
    v.capacity,
    pub_from.feed_updated_at                                  as valid_from,
    pub_to.feed_updated_at                                    as valid_to,
    -- La première version couvre aussi la période antérieure à la première publication collectée,
    -- pour que les états reçus juste avant elle trouvent leur station.
    case when v.version_no = 1 then '-infinity'::timestamptz
         else pub_from.feed_updated_at end                    as effective_from,
    pub_to.feed_updated_at is null                            as is_current,
    case
        when pub_to.feed_updated_at is null then null
        when next_v.station_id is not null
         and next_v.first_publication_no = v.last_publication_no + 1 then 'modification'
        else 'retrait'
    end                                                       as end_reason
from versions as v
join publications as pub_from on pub_from.publication_no = v.first_publication_no
left join publications as pub_to on pub_to.publication_no = v.last_publication_no + 1
left join versions as next_v
    on next_v.station_id = v.station_id and next_v.version_no = v.version_no + 1
