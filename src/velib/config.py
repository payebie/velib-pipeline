"""Configuration lue dans les variables d'environnement, avec des valeurs par défaut pour le poste local."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_GBFS_ROOT = "https://velib-metropole-opendata.smovengo.cloud/opendata/Velib_Metropole"

# Flux collectés : l'état des stations (mis à jour chaque minute) et leurs caractéristiques
# (nom, position, capacité), qui changent rarement.
FEEDS = ("station_information", "station_status")


@dataclass(frozen=True)
class Settings:
    gbfs_root: str
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    http_timeout: float
    raw_retention_days: int

    @property
    def dsn(self) -> str:
        return (
            f"host={self.db_host} port={self.db_port} dbname={self.db_name} "
            f"user={self.db_user} password={self.db_password}"
        )

    def feed_url(self, feed: str) -> str:
        if feed not in FEEDS:
            raise ValueError(f"Flux inconnu : {feed}")
        return f"{self.gbfs_root.rstrip('/')}/{feed}.json"


def get_settings() -> Settings:
    env = os.environ
    return Settings(
        gbfs_root=env.get("VELIB_GBFS_ROOT", DEFAULT_GBFS_ROOT),
        db_host=env.get("VELIB_DB_HOST", "localhost"),
        db_port=int(env.get("VELIB_DB_PORT", "5432")),
        db_name=env.get("VELIB_DB_NAME", "velib"),
        db_user=env.get("VELIB_DB_USER", "velib"),
        db_password=env.get("VELIB_DB_PASSWORD", "velib"),
        http_timeout=float(env.get("VELIB_HTTP_TIMEOUT", "20")),
        raw_retention_days=int(env.get("VELIB_RAW_RETENTION_DAYS", "7")),
    )
