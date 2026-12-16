"""
### Collecte Vélib'

Lit toutes les cinq minutes les deux flux GBFS de Vélib' Métropole et les charge dans
`raw.gbfs_snapshots` :

- `station_status` : vélos et bornettes disponibles par station, publié chaque minute ;
- `station_information` : nom, position et capacité des stations, stocké seulement s'il a changé.

Le chargement est idempotent : une tâche relancée ne crée pas de doublon. Le flux ne donne que
l'état présent, donc une collecte manquée ne peut pas être rattrapée (pas de catchup).
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Asset, dag, task

RAW_SNAPSHOTS = Asset("velib_raw_gbfs_snapshots")


@dag(
    dag_id="velib_collect",
    schedule="*/5 * * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Paris"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=4),
    default_args={
        "retries": 2,
        "retry_delay": timedelta(seconds=30),
        "execution_timeout": timedelta(minutes=2),
    },
    tags=["velib", "collecte"],
    doc_md=__doc__,
)
def velib_collect():
    @task(outlets=[RAW_SNAPSHOTS])
    def collect(feed: str) -> dict:
        from velib.collect import collect_feed

        return collect_feed(feed).as_dict()

    collect.expand(feed=["station_information", "station_status"])


velib_collect()
