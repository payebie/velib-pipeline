"""Collecte d'un flux : lecture, contrôle, chargement. Utilisée par le DAG Airflow et par la CLI."""

from __future__ import annotations

import logging
from pathlib import Path

from velib.config import FEEDS, Settings, get_settings
from velib.extract import fetch_feed, make_session, parse_feed
from velib.load import LoadResult, connect, ensure_schema, load_snapshot

log = logging.getLogger(__name__)


def collect_feed(feed: str, settings: Settings | None = None) -> LoadResult:
    settings = settings or get_settings()
    snap = fetch_feed(feed, settings, make_session())
    with connect(settings.dsn) as conn:
        ensure_schema(conn)
        result = load_snapshot(conn, snap)
    log.info(
        "%s : %s, %d stations, flux du %s",
        feed,
        result.status,
        result.station_count,
        result.feed_updated_at.isoformat(),
    )
    return result


def collect_all(settings: Settings | None = None) -> list[LoadResult]:
    settings = settings or get_settings()
    return [collect_feed(feed, settings) for feed in FEEDS]


def load_file(feed: str, path: str | Path, settings: Settings | None = None) -> LoadResult:
    """Charge un fichier JSON local (jeux d'essai, rejeu d'un flux archivé)."""
    settings = settings or get_settings()
    path = Path(path)
    snap = parse_feed(feed, path.read_bytes(), source_url=path.resolve().as_uri())
    with connect(settings.dsn) as conn:
        ensure_schema(conn)
        return load_snapshot(conn, snap)
