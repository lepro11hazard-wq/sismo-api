"""Tests for M1 helpers: phone hashing, time conversion, CSV parsing, reference data."""

import hashlib

import pytest

from backend.app.routers.seismoscope import parse_csv
from backend.app.util import hash_phone, iso_to_ms, load_data


def test_hash_phone_is_sha256_and_ignores_spaces():
    expected = hashlib.sha256(b"+237677000000").hexdigest()
    assert hash_phone("+237 677 000 000") == expected
    assert hash_phone(None) is None


def test_iso_to_ms_treats_naive_as_utc():
    assert iso_to_ms("1970-01-01T00:00:01") == 1000
    assert iso_to_ms("1970-01-01T01:00:01+01:00") == 1000
    assert iso_to_ms("1970-01-01T00:00:01Z") == 1000


def test_parse_csv_reads_rows():
    text = (
        "scope_id,lat,lon,peak_displacement_mm,direction_deg,recorded_iso\n"
        "SCP-BUEA,4.155,9.24,1.2,45,1970-01-01T00:00:02Z\n"
        "SCP-MUEA,4.11,9.318,0.4,,1970-01-01T00:00:03Z\n"
    )
    rows = parse_csv(text)
    assert len(rows) == 2
    assert rows[0]["recorded_ms"] == 2000
    assert rows[1]["direction_deg"] is None


def test_parse_csv_rejects_missing_column():
    with pytest.raises(ValueError, match="missing columns"):
        parse_csv("scope_id,lat\nX,1\n")


def test_reference_data_files_load():
    assert {s["code"] for s in load_data("stations.json")["stations"]} == {
        "EKT", "ESU", "IDE", "BOJ", "MAL", "BAK",
    }
    assert len(load_data("quarters.json")["quarters"]) >= 14
    assert len(load_data("seismoscopes.json")["seismoscopes"]) >= 3
