"""
### Transformations Vélib'

Toutes les quinze minutes :

1. `dbt source freshness` : échoue si aucun flux n'a été chargé depuis une heure (collecte arrêtée) ;
2. `dbt build` : modèles, historique des stations, agrégats et tests, dans l'ordre des dépendances ;
3. purge des flux d'état bruts déjà transformés et plus anciens que `VELIB_RAW_RETENTION_DAYS`.

Les tests de qualité du flux (capacité dépassée, stations inconnues) sont en avertissement :
ils n'arrêtent pas le pipeline, leurs résultats sont suivis dans `monitoring.dq_status_hourly`.
"""

from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import dag, task

DBT_DIR = os.environ.get("VELIB_DBT_DIR", "/opt/velib/dbt")
DBT_BIN = os.environ.get("VELIB_DBT_BIN", "/opt/airflow/dbt-venv/bin/dbt")
# Fichiers de travail de dbt hors du dossier monté, pour ne rien écrire dans le dépôt.
DBT_ARGS = f"--project-dir {DBT_DIR} --profiles-dir {DBT_DIR} --target-path /tmp/dbt/target --log-path /tmp/dbt/logs"


@dag(
    dag_id="velib_transform",
    schedule="7,22,37,52 * * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Paris"),
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=14),
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["velib", "dbt"],
    doc_md=__doc__,
)
def velib_transform():
    freshness = BashOperator(task_id="dbt_source_freshness", bash_command=f"{DBT_BIN} source freshness {DBT_ARGS}")
    build = BashOperator(task_id="dbt_build", bash_command=f"{DBT_BIN} build {DBT_ARGS}")

    @task
    def purge_raw() -> int:
        from velib.config import get_settings
        from velib.load import connect, purge_processed_status

        settings = get_settings()
        with connect(settings.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("select max(loaded_at) from staging.stg_velib__station_status")
                processed_until = cur.fetchone()[0]
            return purge_processed_status(conn, settings.raw_retention_days, processed_until)

    freshness >> build >> purge_raw()


velib_transform()
