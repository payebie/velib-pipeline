"""Tableau de bord du pipeline Vélib' : lit les tables produites par dbt (schémas marts et monitoring)."""

from __future__ import annotations

import os
from decimal import Decimal

import pandas as pd
import psycopg
import streamlit as st

st.set_page_config(page_title="Pipeline Vélib'", layout="wide")

DSN = (
    f"host={os.environ.get('VELIB_DB_HOST', 'localhost')} port={os.environ.get('VELIB_DB_PORT', '5432')} "
    f"dbname={os.environ.get('VELIB_DB_NAME', 'velib')} user={os.environ.get('VELIB_DB_USER', 'velib')} "
    f"password={os.environ.get('VELIB_DB_PASSWORD', 'velib')}"
)


@st.cache_data(ttl=60)
def query(sql: str) -> pd.DataFrame:
    with psycopg.connect(DSN, connect_timeout=5) as conn, conn.cursor() as cur:
        cur.execute(sql)
        cols = [c.name for c in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    # Les colonnes numeric de PostgreSQL arrivent en Decimal : conversion en nombres pour les graphiques.
    for col in df.columns:
        if df[col].map(lambda v: isinstance(v, Decimal)).any():
            df[col] = df[col].astype(float)
    return df


def tables_ready() -> bool:
    try:
        found = query(
            "select count(*) as n from information_schema.tables where table_schema = 'marts' "
            "and table_name in ('fct_station_status', 'dim_stations', 'mart_network_hourly')"
        )
    except psycopg.OperationalError:
        return False
    return int(found.iloc[0, 0]) == 3


st.title("Vélib' Métropole : disponibilité des stations")
st.caption(
    "Flux GBFS collectés toutes les 5 minutes par Airflow, transformés par dbt toutes les 15 minutes. "
    "Données : Vélib' Métropole, Licence Ouverte."
)

if not tables_ready():
    st.info(
        "Les tables n'existent pas encore : elles apparaissent après la première transformation dbt "
        "(au plus tard 15 minutes après le démarrage). Rechargez la page ensuite."
    )
    st.stop()

latest = query(
    """
    select s.station_id, coalesce(d.station_name, 'Station ' || s.station_id) as station,
           d.latitude::float as lat, d.longitude::float as lon, s.capacity,
           s.bikes_available, s.mechanical_available, s.ebike_available, s.docks_available,
           s.is_operational, s.is_empty, s.is_full, s.feed_updated_at_local
    from marts.fct_station_status as s
    left join marts.dim_stations as d using (station_id)
    where s.feed_updated_at = (select max(feed_updated_at) from marts.fct_station_status)
    """
)

if latest.empty:
    st.info("Aucun état de station transformé pour l'instant.")
    st.stop()

operational = latest[latest["is_operational"]]
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Stations en service", f"{len(operational):,}".replace(",", " "))
c2.metric("Vélos disponibles", f"{int(operational['bikes_available'].sum()):,}".replace(",", " "))
c3.metric("dont électriques", f"{int(operational['ebike_available'].sum()):,}".replace(",", " "))
c4.metric("Stations vides", int(operational["is_empty"].sum()))
c5.metric("Stations pleines", int(operational["is_full"].sum()))
st.caption(f"État du réseau au {latest['feed_updated_at_local'].max():%d/%m/%Y à %H:%M} (heure de Paris).")

st.subheader("Carte des stations")
mapped = operational.dropna(subset=["lat", "lon"]).copy()
mapped["color"] = mapped.apply(
    lambda r: "#c0392b" if r["is_empty"] else ("#2c3e91" if r["is_full"] else "#2f6f4f"), axis=1
)
mapped["size"] = 20 + mapped["bikes_available"].clip(upper=40) * 4
st.map(mapped, latitude="lat", longitude="lon", color="color", size="size")
st.caption(
    "Rouge : station vide. Bleu : station pleine. Vert : vélos et places disponibles ; taille selon le nombre de vélos."
)

st.subheader("Le réseau heure par heure")
network = query(
    """
    select hour_start_local as heure, avg_bikes_available as velos_disponibles,
           avg_stations_empty as stations_vides, avg_stations_full as stations_pleines,
           ebike_share as part_electriques
    from marts.mart_network_hourly order by hour_start
    """
)
left, right = st.columns(2)
left.markdown("Vélos disponibles (moyenne de l'heure)")
left.line_chart(network, x="heure", y="velos_disponibles")
right.markdown("Stations vides et pleines (moyenne de l'heure)")
right.line_chart(network, x="heure", y=["stations_vides", "stations_pleines"])

st.subheader("Stations le plus souvent vides")
empty = query(
    """
    select coalesce(d.station_name, 'Station ' || h.station_id) as station,
           round(100 * sum(h.share_empty * h.operational_snapshot_count) / sum(h.operational_snapshot_count), 1)
               as pct_temps_vide,
           sum(h.operational_snapshot_count) as releves
    from marts.fct_station_hourly as h
    left join marts.dim_stations as d using (station_id)
    where h.operational_snapshot_count > 0
    group by 1
    having sum(h.operational_snapshot_count) >= 12
    order by pct_temps_vide desc, releves desc
    limit 15
    """
)
st.dataframe(empty, hide_index=True, width="stretch")

st.subheader("Qualité des données")
dq = query(
    """
    select hour_start at time zone 'Europe/Paris' as heure, snapshots_received as flux_recus,
           collection_completeness as completude, unknown_station_rows as etats_station_inconnue,
           exceeds_capacity_rows as etats_capacite_depassee, stale_installed_rows as etats_signal_fige
    from monitoring.dq_status_hourly order by hour_start desc limit 48
    """
)
st.dataframe(dq, hide_index=True, width="stretch")
