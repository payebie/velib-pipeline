"""Intégrité des DAG : import sans erreur, planification et enchaînement attendus. Demande Airflow installé."""

from pathlib import Path

import pytest

pytest.importorskip("airflow")

DAGS_DIR = Path(__file__).resolve().parents[1] / "dags"


@pytest.fixture(scope="module")
def dagbag():
    try:
        from airflow.dag_processing.dagbag import DagBag
    except ImportError:  # versions d'Airflow où DagBag est resté dans airflow.models
        from airflow.models import DagBag
    return DagBag(dag_folder=str(DAGS_DIR))


def test_dags_import_without_errors(dagbag):
    assert dagbag.import_errors == {}
    assert set(dagbag.dag_ids) == {"velib_collect", "velib_transform"}


def test_collect_dag(dagbag):
    dag = dagbag.get_dag("velib_collect")
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    assert {t.task_id for t in dag.tasks} == {"collect"}


def test_transform_dag_order(dagbag):
    dag = dagbag.get_dag("velib_transform")
    freshness = dag.get_task("dbt_source_freshness")
    assert freshness.downstream_task_ids == {"dbt_build"}
    assert dag.get_task("dbt_build").downstream_task_ids == {"purge_raw"}
