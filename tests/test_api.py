"""Tests de l'API du tableau de bord, sur les tables construites par dbt à partir des jeux d'essai.

Lancés par le job dbt de la CI, après les deux `dbt build`. Ailleurs (pas de FastAPI installé,
ou base sans le schéma marts), ils sont ignorés.
"""

import sys
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx2")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboard"))
import api  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def client():
    try:
        ready = api.tables_ready()
    except Exception as exc:  # base injoignable
        pytest.skip(f"base indisponible : {exc}")
    if not ready:
        pytest.skip("tables marts absentes : lancer dbt build sur les jeux d'essai d'abord")
    return TestClient(api.app)


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "tables_ready": True}


def test_now_reprend_le_dernier_releve_et_celui_d_il_y_a_une_heure(client):
    body = client.get("/api/now").json()
    assert body["ready"] is True
    current = body["current"]
    assert current["feed_updated_at"].startswith("2026-12-14T08:05:00")
    assert current["feed_updated_at_local"] == "2026-12-14T09:05:00"
    assert current["stations_reporting"] == 5
    assert current["bikes_available"] == current["mechanical_available"] + current["ebike_available"]
    assert body["hour_ago"]["feed_updated_at"].startswith("2026-12-14T07:05:00")


def test_stations(client):
    stations = client.get("/api/stations").json()["stations"]
    # Cinq stations dans le dernier flux, dont une retirée de la liste des stations : quatre sur la carte.
    assert len(stations) == 4
    assert {s["state"] for s in stations} <= {"ok", "empty", "full", "closed"}
    for s in stations:
        assert -90 <= s["lat"] <= 90 and -180 <= s["lon"] <= 180
        if s["state"] == "empty":
            assert s["bikes"] == 0
    assert len({s["id"] for s in stations}) == len(stations)


def test_network_ordonne_dans_le_temps(client):
    snapshots = client.get("/api/network").json()["snapshots"]
    assert len(snapshots) == 3
    assert [s["t"] for s in snapshots] == sorted(s["t"] for s in snapshots)


def test_station(client):
    body = client.get("/api/station/100000002").json()
    assert body["summary"]["capacity"] == 32
    assert body["summary"]["station_name"] == "Station essai B"
    assert len(body["recent"]) == 3


def test_station_inconnue(client):
    assert client.get("/api/station/1").status_code == 404


def test_classements_exigent_assez_de_releves(client):
    body = client.get("/api/rankings").json()
    # Trois relevés seulement dans les jeux d'essai : en dessous du seuil, aucune station n'est classée.
    assert body["empty"] == [] and body["full"] == []


def test_qualite_signale_la_publication_sans_code(client):
    body = client.get("/api/quality").json()
    assert max(p["missing_station_code"] for p in body["publications"]) == 4


def test_page_servie(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Le réseau Vélib' en direct" in response.text
