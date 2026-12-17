import json
from datetime import UTC, datetime

import pytest

from velib.config import get_settings
from velib.extract import FeedFormatError, content_hash, fetch_feed, parse_feed


def test_parse_velib_status_feed(fixture_bytes):
    snap = parse_feed("station_status", fixture_bytes("station_status_1.json"), "file://x")
    assert snap.feed_updated_at == datetime(2026, 12, 14, 7, 0, tzinfo=UTC)
    assert snap.station_count == 6
    assert snap.ttl == 3600
    assert len(snap.payload_sha256) == 64


def test_standard_last_updated_field_is_accepted():
    body = json.dumps(
        {
            "last_updated": 1797231600,
            "ttl": 60,
            "data": {"stations": [{"station_id": "1", "num_bikes_available": 1, "num_docks_available": 2}]},
        }
    )
    snap = parse_feed("station_status", body, "file://x")
    assert snap.feed_updated_at.year == 2026


@pytest.mark.parametrize(
    "body, message",
    [
        (b"<html>maintenance</html>", "JSON invalide"),
        (b"[]", "objet JSON"),
        (b'{"lastUpdatedOther": 1797231600, "data": {"stations": []}}', "absente ou vide"),
        (
            b'{"data": {"stations": [{"station_id": 1, "num_bikes_available": 1, "num_docks_available": 1}]}}',
            "Horodatage",
        ),
    ],
)
def test_unusable_feeds_are_rejected(body, message):
    with pytest.raises(FeedFormatError, match=message):
        parse_feed("station_status", body, "file://x")


def test_feed_with_mostly_incomplete_stations_is_rejected():
    stations = [{"station_id": i, "num_bikes_available": 1} for i in range(10)]  # pas de num_docks_available
    body = json.dumps({"lastUpdatedOther": 1797231600, "data": {"stations": stations}})
    with pytest.raises(FeedFormatError, match="10 stations sur 10"):
        parse_feed("station_status", body, "file://x")


def test_a_few_incomplete_stations_do_not_block_loading():
    stations = [{"station_id": i, "num_bikes_available": 1, "num_docks_available": 1} for i in range(40)]
    stations.append({"station_id": 99})
    body = json.dumps({"lastUpdatedOther": 1797231600, "data": {"stations": stations}})
    assert parse_feed("station_status", body, "file://x").station_count == 41


def test_content_hash_ignores_feed_timestamp(fixture_bytes):
    payload = json.loads(fixture_bytes("station_information.json"))
    republished = dict(payload, lastUpdatedOther=payload["lastUpdatedOther"] + 60)
    assert content_hash(payload) == content_hash(republished)
    changed = json.loads(fixture_bytes("station_information_v2.json"))
    assert content_hash(payload) != content_hash(changed)


def test_content_hash_ignores_station_order(fixture_bytes):
    # Constaté sur le flux réel : environ une fois par heure, mêmes stations dans un autre ordre.
    payload = json.loads(fixture_bytes("station_information.json"))
    shuffled = json.loads(json.dumps(payload))
    shuffled["data"]["stations"].reverse()
    assert content_hash(payload) == content_hash(shuffled)


def test_unknown_feed_is_refused():
    with pytest.raises(ValueError):
        parse_feed("free_bike_status", b"{}", "file://x")


def test_fetch_feed_uses_configured_url_and_timeout(fixture_bytes, monkeypatch):
    calls = {}

    class FakeResponse:
        content = fixture_bytes("station_status_1.json")

        def raise_for_status(self):
            pass

    class FakeSession:
        def get(self, url, timeout):
            calls.update(url=url, timeout=timeout)
            return FakeResponse()

    monkeypatch.setenv("VELIB_GBFS_ROOT", "https://exemple.test/gbfs/")
    monkeypatch.setenv("VELIB_HTTP_TIMEOUT", "7")
    snap = fetch_feed("station_status", get_settings(), FakeSession())
    assert calls == {"url": "https://exemple.test/gbfs/station_status.json", "timeout": 7.0}
    assert snap.source_url == calls["url"]
