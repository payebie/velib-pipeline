"""Chargement des flux bruts dans PostgreSQL (couche raw), sans doublon.

Chaque flux reçu est stocké tel quel en JSONB, une ligne par flux. La clé (flux, horodatage)
rend le chargement idempotent : relancer une tâche ne duplique rien. Pour les caractéristiques
des stations, republiées chaque minute à l'identique, seule une nouvelle version du contenu est stockée.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg.types.json import Jsonb

from velib.extract import FeedSnapshot

DDL = """
create schema if not exists raw;

create table if not exists raw.gbfs_snapshots (
    snapshot_id     bigint generated always as identity primary key,
    feed            text        not null check (feed in ('station_information', 'station_status')),
    feed_updated_at timestamptz not null,
    ttl             integer,
    station_count   integer     not null,
    payload_sha256  char(64)    not null,
    payload         jsonb       not null,
    source_url      text        not null,
    fetched_at      timestamptz not null,
    loaded_at       timestamptz not null default now(),
    unique (feed, feed_updated_at)
);

create index if not exists gbfs_snapshots_feed_loaded_at_idx on raw.gbfs_snapshots (feed, loaded_at);

comment on table raw.gbfs_snapshots is
    'Flux GBFS Vélib'' bruts, une ligne par flux reçu. Clé (feed, feed_updated_at) : chargement idempotent.';
"""


@dataclass(frozen=True)
class LoadResult:
    feed: str
    status: str  # inserted | duplicate | unchanged
    feed_updated_at: datetime
    station_count: int
    snapshot_id: int | None = None

    def as_dict(self) -> dict:
        return {
            "feed": self.feed,
            "status": self.status,
            "feed_updated_at": self.feed_updated_at.isoformat(),
            "station_count": self.station_count,
            "snapshot_id": self.snapshot_id,
        }


def connect(dsn: str) -> psycopg.Connection:
    return psycopg.connect(dsn, connect_timeout=10)


def ensure_schema(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(DDL)
    conn.commit()


def load_snapshot(conn: psycopg.Connection, snap: FeedSnapshot) -> LoadResult:
    with conn.cursor() as cur:
        if snap.feed == "station_information":
            cur.execute(
                "select payload_sha256 from raw.gbfs_snapshots where feed = %s order by feed_updated_at desc limit 1",
                (snap.feed,),
            )
            row = cur.fetchone()
            if row and row[0] == snap.payload_sha256:
                conn.commit()
                return LoadResult(snap.feed, "unchanged", snap.feed_updated_at, snap.station_count)

        cur.execute(
            """
            insert into raw.gbfs_snapshots
                (feed, feed_updated_at, ttl, station_count, payload_sha256, payload, source_url, fetched_at)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (feed, feed_updated_at) do nothing
            returning snapshot_id
            """,
            (
                snap.feed,
                snap.feed_updated_at,
                snap.ttl,
                snap.station_count,
                snap.payload_sha256,
                Jsonb(snap.payload),
                snap.source_url,
                snap.fetched_at,
            ),
        )
        row = cur.fetchone()
    conn.commit()
    if row is None:
        return LoadResult(snap.feed, "duplicate", snap.feed_updated_at, snap.station_count)
    return LoadResult(snap.feed, "inserted", snap.feed_updated_at, snap.station_count, row[0])


def purge_processed_status(conn: psycopg.Connection, retention_days: int, processed_until: datetime | None) -> int:
    """Supprime les flux d'état déjà transformés par dbt et plus anciens que la durée de rétention.

    Un flux n'est jamais supprimé tant que dbt ne l'a pas lu (``processed_until`` vient du modèle
    de staging). Les caractéristiques des stations, peu volumineuses, sont toutes conservées.
    """
    if processed_until is None:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            """
            delete from raw.gbfs_snapshots
            where feed = 'station_status'
              and loaded_at <= %s
              and loaded_at < now() - make_interval(days => %s)
            """,
            (processed_until, retention_days),
        )
        deleted = cur.rowcount
    conn.commit()
    return deleted
