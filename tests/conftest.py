from __future__ import annotations

import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_bytes():
    return lambda name: (FIXTURES / name).read_bytes()


@pytest.fixture
def db_conn():
    """Connexion à une base de test vide (variables VELIB_DB_*). Ignoré si aucune base n'est joignable."""
    psycopg = pytest.importorskip("psycopg")
    from velib.config import get_settings
    from velib.load import ensure_schema

    if os.environ.get("VELIB_SKIP_DB_TESTS") == "1":
        pytest.skip("tests base de données désactivés")
    try:
        conn = psycopg.connect(get_settings().dsn, connect_timeout=3)
    except psycopg.OperationalError as exc:
        pytest.skip(f"base PostgreSQL non joignable : {exc}")
    ensure_schema(conn)
    with conn.cursor() as cur:
        cur.execute("truncate raw.gbfs_snapshots restart identity")
    conn.commit()
    yield conn
    conn.close()
