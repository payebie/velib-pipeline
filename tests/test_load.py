from datetime import UTC, datetime, timedelta

import pytest

from velib.extract import parse_feed
from velib.load import load_snapshot, purge_processed_status

pytestmark = pytest.mark.db


def snapshot(fixture_bytes, feed, name):
    return parse_feed(feed, fixture_bytes(name), f"file://{name}")


def test_status_load_is_idempotent(db_conn, fixture_bytes):
    snap = snapshot(fixture_bytes, "station_status", "station_status_1.json")
    assert load_snapshot(db_conn, snap).status == "inserted"
    assert load_snapshot(db_conn, snap).status == "duplicate"
    with db_conn.cursor() as cur:
        cur.execute("select count(*), max(station_count) from raw.gbfs_snapshots")
        assert cur.fetchone() == (1, 6)


def test_unchanged_station_information_is_not_stored_again(db_conn, fixture_bytes):
    first = snapshot(fixture_bytes, "station_information", "station_information.json")
    assert load_snapshot(db_conn, first).status == "inserted"
    # Même contenu republié une minute plus tard : rien de nouveau à stocker.
    republished = first.__class__(**{**first.__dict__, "feed_updated_at": first.feed_updated_at + timedelta(minutes=1)})
    assert load_snapshot(db_conn, republished).status == "unchanged"
    changed = snapshot(fixture_bytes, "station_information", "station_information_v2.json")
    assert load_snapshot(db_conn, changed).status == "inserted"


def test_purge_only_removes_old_status_already_processed(db_conn, fixture_bytes):
    for name in ("station_status_1.json", "station_status_2.json", "station_status_3.json"):
        load_snapshot(db_conn, snapshot(fixture_bytes, "station_status", name))
    load_snapshot(db_conn, snapshot(fixture_bytes, "station_information", "station_information.json"))
    with db_conn.cursor() as cur:
        # Les deux premiers flux ont été chargés il y a dix et neuf jours, le troisième aujourd'hui.
        cur.execute("update raw.gbfs_snapshots set loaded_at = now() - interval '10 days' where snapshot_id = 1")
        cur.execute("update raw.gbfs_snapshots set loaded_at = now() - interval '9 days' where snapshot_id = 2")
        cur.execute("update raw.gbfs_snapshots set loaded_at = now() - interval '10 days' where snapshot_id = 4")
    db_conn.commit()

    # dbt n'a encore rien lu : rien n'est supprimé.
    assert purge_processed_status(db_conn, retention_days=7, processed_until=None) == 0
    # dbt a lu jusqu'au premier flux seulement : seul celui-ci peut partir.
    with db_conn.cursor() as cur:
        cur.execute("select loaded_at from raw.gbfs_snapshots where snapshot_id = 1")
        first_loaded = cur.fetchone()[0]
    assert purge_processed_status(db_conn, retention_days=7, processed_until=first_loaded) == 1
    # Tout est lu : le flux récent reste, ainsi que les caractéristiques des stations.
    purge_processed_status(db_conn, retention_days=7, processed_until=datetime.now(UTC))
    with db_conn.cursor() as cur:
        cur.execute("select feed, count(*) from raw.gbfs_snapshots group by feed order by feed")
        assert cur.fetchall() == [("station_information", 1), ("station_status", 1)]
