"""Lecture des flux GBFS de Vélib' Métropole et contrôle minimal de leur format.

Le flux Vélib' suit GBFS 1.0 avec quelques particularités : l'horodatage du flux s'appelle
``lastUpdatedOther`` (au lieu de ``last_updated``), chaque station porte aussi un ``stationCode``,
et le détail des vélos disponibles est une liste d'objets à une clé
(``[{"mechanical": 2}, {"ebike": 3}]``). Le parseur accepte les deux variantes d'horodatage.

Le contrôle est volontairement minimal : il rejette un flux inexploitable (JSON invalide,
pas de stations, horodatage absent), mais ne corrige rien. Les incohérences de contenu
(plus de vélos que de places, par exemple) sont mesurées plus loin, par les tests dbt.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from velib.config import FEEDS, Settings

USER_AGENT = "velib-pipeline (projet portfolio ; github.com/payebie/velib-pipeline)"

# Champs indispensables par flux : sans eux, la suite du pipeline ne peut rien calculer.
REQUIRED_STATION_FIELDS = {
    "station_information": ("station_id", "name", "lat", "lon", "capacity"),
    "station_status": ("station_id", "num_bikes_available", "num_docks_available"),
}


class FeedFormatError(ValueError):
    """Le flux reçu ne peut pas être chargé tel quel."""


@dataclass(frozen=True)
class FeedSnapshot:
    feed: str
    source_url: str
    feed_updated_at: datetime
    ttl: int | None
    station_count: int
    payload: dict
    payload_sha256: str
    fetched_at: datetime


def _feed_timestamp(payload: dict) -> datetime:
    raw = payload.get("last_updated", payload.get("lastUpdatedOther"))
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or raw <= 0:
        raise FeedFormatError("Horodatage du flux absent ou invalide (last_updated / lastUpdatedOther)")
    return datetime.fromtimestamp(int(raw), tz=UTC)


def content_hash(payload: dict) -> str:
    """Empreinte du contenu des stations, indépendante de l'horodatage du flux et de l'ordre des stations.

    Le flux des caractéristiques est republié chaque minute avec un nouvel horodatage même quand
    rien ne change, et environ une fois par heure avec les mêmes stations dans un autre ordre.
    L'empreinte permet de ne stocker que les versions dont le contenu a réellement changé.
    """
    data = dict(payload.get("data") or {})
    stations = data.get("stations")
    if isinstance(stations, list):
        data["stations"] = sorted(stations, key=lambda s: str(s.get("station_id", "")) if isinstance(s, dict) else "")
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def parse_feed(feed: str, body: bytes | str, source_url: str, fetched_at: datetime | None = None) -> FeedSnapshot:
    if feed not in FEEDS:
        raise ValueError(f"Flux inconnu : {feed}")
    try:
        payload = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise FeedFormatError(f"{feed} : JSON invalide ({exc})") from exc
    if not isinstance(payload, dict):
        raise FeedFormatError(f"{feed} : un objet JSON est attendu à la racine")

    stations = (payload.get("data") or {}).get("stations")
    if not isinstance(stations, list) or not stations:
        raise FeedFormatError(f"{feed} : liste data.stations absente ou vide")

    required = REQUIRED_STATION_FIELDS[feed]
    incomplete = [i for i, s in enumerate(stations) if not isinstance(s, dict) or any(k not in s for k in required)]
    # Quelques stations incomplètes n'empêchent pas le chargement ; un flux majoritairement
    # incomplet signale un changement de format, qu'il vaut mieux voir échouer tout de suite.
    if len(incomplete) > len(stations) * 0.05:
        raise FeedFormatError(
            f"{feed} : {len(incomplete)} stations sur {len(stations)} sans les champs {', '.join(required)}"
        )

    ttl = payload.get("ttl")
    return FeedSnapshot(
        feed=feed,
        source_url=source_url,
        feed_updated_at=_feed_timestamp(payload),
        ttl=int(ttl) if isinstance(ttl, (int, float)) and not isinstance(ttl, bool) else None,
        station_count=len(stations),
        payload=payload,
        payload_sha256=content_hash(payload),
        fetched_at=fetched_at or datetime.now(UTC),
    )


def make_session(retries: int = 3) -> requests.Session:
    """Session HTTP avec nouvelles tentatives espacées sur les erreurs temporaires (429, 5xx)."""
    retry = Retry(
        total=retries,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.mount("http://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = USER_AGENT
    return session


def fetch_feed(feed: str, settings: Settings, session: requests.Session | None = None) -> FeedSnapshot:
    url = settings.feed_url(feed)
    session = session or make_session()
    response = session.get(url, timeout=settings.http_timeout)
    response.raise_for_status()
    return parse_feed(feed, response.content, url, fetched_at=datetime.now(UTC))
