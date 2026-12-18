"""API du tableau de bord Vélib' : lit les tables produites par dbt et sert l'interface statique."""

from __future__ import annotations

import os
import time
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import dict_row

STATIC = Path(__file__).parent / "static"
CACHE_SECONDS = 30
MIN_SNAPSHOTS_FOR_RANKING = 36  # trois heures de relevés en service au moins

app = FastAPI(title="Tableau de bord Vélib'", docs_url=None, redoc_url=None)


def dsn() -> str:
    env = os.environ
    return (
        f"host={env.get('VELIB_DB_HOST', 'localhost')} port={env.get('VELIB_DB_PORT', '5432')} "
        f"dbname={env.get('VELIB_DB_NAME', 'velib')} user={env.get('VELIB_DB_USER', 'velib')} "
        f"password={env.get('VELIB_DB_PASSWORD', 'velib')}"
    )


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def query(sql: str, params: tuple = ()) -> list[dict]:
    with psycopg.connect(dsn(), connect_timeout=5, row_factory=dict_row) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [{k: _plain(v) for k, v in row.items()} for row in rows]


_cache: dict[tuple, tuple[float, object]] = {}


def cached(key: tuple, compute):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = compute()
    _cache[key] = (time.monotonic(), value)
    return value


def tables_ready() -> bool:
    rows = query(
        "select count(*) as n from information_schema.tables where table_schema = 'marts' "
        "and table_name in ('mart_network_snapshot', 'mart_station_summary', 'fct_station_status')"
    )
    return rows[0]["n"] == 3


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(_request, exc):
    return JSONResponse(status_code=503, content={"detail": "Base de données injoignable", "error": str(exc)[:200]})


@app.get("/api/health")
def health():
    return {"status": "ok", "tables_ready": tables_ready()}


@app.get("/api/now")
def now():
    def compute():
        if not tables_ready():
            return {"ready": False}
        latest = query("select * from marts.mart_network_snapshot order by feed_updated_at desc limit 1")
        if not latest:
            return {"ready": False}
        current = latest[0]
        hour_ago = query(
            """
            select * from marts.mart_network_snapshot
            where feed_updated_at <= %s::timestamptz - interval '55 minutes'
            order by feed_updated_at desc limit 1
            """,
            (current["feed_updated_at"],),
        )
        typical = query(
            """
            select * from marts.mart_network_hour_of_day
            where is_weekend = (extract(isodow from %s::timestamp) in (6, 7))
              and local_hour = extract(hour from %s::timestamp)
            """,
            (current["feed_updated_at_local"], current["feed_updated_at_local"]),
        )
        loaded = query("select max(loaded_at) as last_loaded_at from raw.gbfs_snapshots where feed = 'station_status'")
        period = query(
            "select min(feed_updated_at) as first_snapshot, count(*) as snapshots from marts.mart_network_snapshot"
        )
        return {
            "ready": True,
            "current": current,
            "hour_ago": hour_ago[0] if hour_ago else None,
            "typical": typical[0] if typical else None,
            "last_loaded_at": loaded[0]["last_loaded_at"],
            "period": period[0],
        }

    return cached(("now",), compute)


@app.get("/api/stations")
def stations():
    def compute():
        rows = query(
            """
            select s.station_id as id, coalesce(d.station_name, 'Station ' || s.station_id) as name,
                   d.latitude::float as lat, d.longitude::float as lon, s.capacity,
                   s.bikes_available as bikes, s.mechanical_available as mechanical,
                   s.ebike_available as ebikes, s.docks_available as docks,
                   case when not s.is_operational then 'closed'
                        when s.is_empty then 'empty'
                        when s.is_full then 'full'
                        else 'ok' end as state,
                   s.is_stale as stale, m.share_empty, m.share_full
            from marts.fct_station_status as s
            left join marts.dim_stations as d using (station_id)
            left join marts.mart_station_summary as m using (station_id)
            where s.feed_updated_at = (select max(feed_updated_at) from marts.fct_station_status)
              and d.latitude is not null
            """
        )
        return {"stations": rows}

    return cached(("stations",), compute)


@app.get("/api/network")
def network():
    def compute():
        rows = query(
            """
            select feed_updated_at_local as t, bikes_available as bikes, mechanical_available as mechanical,
                   ebike_available as ebikes, docks_available as docks, stations_empty as empty,
                   stations_full as full, stations_operational as operational
            from marts.mart_network_snapshot order by feed_updated_at
            """
        )
        profile = query("select * from marts.mart_network_hour_of_day order by is_weekend, local_hour")
        return {"snapshots": rows, "hour_of_day": profile}

    return cached(("network",), compute)


@app.get("/api/station/{station_id}")
def station(station_id: int):
    def compute():
        summary = query("select * from marts.mart_station_summary where station_id = %s", (station_id,))
        if not summary:
            return None
        recent = query(
            """
            select feed_updated_at_local as t, bikes_available as bikes, mechanical_available as mechanical,
                   ebike_available as ebikes, docks_available as docks, capacity, is_operational as operational
            from marts.fct_station_status
            where station_id = %s
              and feed_updated_at > (select max(feed_updated_at) from marts.fct_station_status) - interval '48 hours'
            order by feed_updated_at
            """,
            (station_id,),
        )
        profile = query(
            """
            select is_weekend, local_hour, days_observed, avg_bikes_available, avg_ebike_available,
                   share_empty, share_full
            from marts.mart_station_daily_profile where station_id = %s order by is_weekend, local_hour
            """,
            (station_id,),
        )
        return {"summary": summary[0], "recent": recent, "profile": profile}

    result = cached(("station", station_id), compute)
    if result is None:
        raise HTTPException(status_code=404, detail="Station inconnue")
    return result


@app.get("/api/rankings")
def rankings():
    def compute():
        base = """
            select station_id as id, station_name as name, capacity, share_empty, share_full,
                   avg_bikes_available, operational_snapshots
            from marts.mart_station_summary
            where operational_snapshots >= %s and {col} > 0
            order by {col} desc, operational_snapshots desc
            limit 10
        """
        return {
            "empty": query(base.format(col="share_empty"), (MIN_SNAPSHOTS_FOR_RANKING,)),
            "full": query(base.format(col="share_full"), (MIN_SNAPSHOTS_FOR_RANKING,)),
            "never_empty": query(
                "select count(*) as n, count(*) filter (where share_empty = 0) as never_empty "
                "from marts.mart_station_summary where operational_snapshots >= %s",
                (MIN_SNAPSHOTS_FOR_RANKING,),
            )[0],
        }

    return cached(("rankings",), compute)


@app.get("/api/quality")
def quality():
    def compute():
        hourly = query(
            """
            select hour_start at time zone 'Europe/Paris' as hour, collection_runs, collection_runs_expected,
                   station_rows, exceeds_capacity_rows, stale_installed_rows, unknown_station_rows
            from monitoring.dq_status_hourly
            where hour_start > (select max(hour_start) from monitoring.dq_status_hourly) - interval '48 hours'
            order by hour_start
            """
        )
        totals = query(
            """
            select sum(collection_runs) as runs,
                   sum(least(collection_runs, collection_runs_expected)) as runs_capped,
                   count(*) * max(collection_runs_expected) as expected
            from monitoring.dq_status_hourly
            -- la première et la dernière heure sont incomplètes par construction
            where hour_start > (select min(hour_start) from monitoring.dq_status_hourly)
              and hour_start < (select max(hour_start) from monitoring.dq_status_hourly)
            """
        )[0]
        publications = query(
            """
            select published_at at time zone 'Europe/Paris' as published_at, stations, missing_station_code,
                   missing_station_name, missing_capacity, missing_coordinates
            from monitoring.dq_information_publications
            where missing_station_code + missing_station_name + missing_capacity + missing_coordinates > 0
            order by published_at desc limit 10
            """
        )
        now_rows = query(
            """
            select count(*) filter (where is_stale) as stale, count(*) filter (where exceeds_capacity) as over_capacity,
                   count(*) filter (where not is_known_station) as unknown, count(*) as stations
            from marts.fct_station_status
            where feed_updated_at = (select max(feed_updated_at) from marts.fct_station_status)
            """
        )[0]
        return {"hourly": hourly, "totals": totals, "publications": publications, "now": now_rows}

    return cached(("quality",), compute)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
