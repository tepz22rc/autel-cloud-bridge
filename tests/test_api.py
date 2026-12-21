"""Uji API tanpa broker MQTT: startup (koneksi MQTT) tidak dijalankan, database disiapkan manual."""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import db
import main
import security

db.conn()
security.ensure_admin()
client = TestClient(main.app)  # tanpa "with": event startup tidak dijalankan


def login(user="admin", pw="test-admin-pass"):
    r = client.post("/api/v1/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_health_without_auth():
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_auth_required():
    assert client.get("/api/v1/devices").status_code == 401


def test_bad_password():
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "salah"})
    assert r.status_code == 401


def test_error_lookup_endpoint():
    r = client.get("/api/v1/errors?code=560002", headers=login())
    assert r.status_code == 200
    assert "already live streaming" in r.json()["text"]


def test_password_hash_roundtrip():
    h = security.hash_pw("rahasia")
    assert security.check_pw("rahasia", h)
    assert not security.check_pw("salah", h)


def test_api_key_format():
    key, digest, prefix = security.new_api_key()
    assert key.startswith("acc_") and len(digest) == 64 and key.startswith(prefix)


# ---- batas keamanan terbang (wajib dipertahankan, lihat CONTRIBUTING.md)
HOME = (-6.914744, 107.609810)


@pytest.fixture
def drone_at_home(monkeypatch):
    monkeypatch.setattr(main, "drone_pos", lambda gw: HOME)


def target(**kw):
    base = {"lat": HOME[0], "lon": HOME[1], "height": 30, "speed": 5}
    return main.Target(**{**base, **kw})


def test_target_ok(drone_at_home):
    assert main.validate_target("GW", target(lat=HOME[0] + 0.0005)) < 100


def test_height_limit(drone_at_home):
    with pytest.raises(HTTPException) as e:
        main.validate_target("GW", target(height=500))
    assert e.value.status_code == 400


def test_distance_limit(drone_at_home):
    with pytest.raises(HTTPException) as e:
        main.validate_target("GW", target(lat=HOME[0] + 0.1))  # ±11 km
    assert e.value.status_code == 400


def test_no_gps_rejected(monkeypatch):
    monkeypatch.setattr(main, "drone_pos", lambda gw: None)
    with pytest.raises(HTTPException) as e:
        main.validate_target("GW", target())
    assert e.value.status_code == 409
