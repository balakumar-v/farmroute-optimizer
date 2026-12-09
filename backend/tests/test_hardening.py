"""Fail-closed admin auth in production, and per-device sensor keys (auth.startup_check / admin_guard / authorize_sensor).

The pure tests use a minimal request object; the TestClient tests answer before any database access, so no Postgres is needed.
"""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import auth
from fastapi import HTTPException

ROOM_KEY = "room-device-key-0123456789"
VEHICLE_KEY = "vehicle-device-key-0123456789"


def _req(path="/farmers", bearer=None):
    headers = {"authorization": f"Bearer {bearer}"} if bearer else {}
    return SimpleNamespace(url=SimpleNamespace(path=path), headers=headers)


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("ADMIN_TOKEN", "ADMIN_AUTH", "FARMROUTE_ENV", "RENDER", "SENSOR_KEYS"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def _status(fn, *args):
    try:
        fn(*args)
    except HTTPException as e:
        return e.status_code
    return None


# ---------------------------------------------------------------- production detection and startup check
def test_is_production_from_env_and_render(clean_env):
    assert not auth.is_production()
    clean_env.setenv("RENDER", "true")
    assert auth.is_production()
    clean_env.setenv("FARMROUTE_ENV", "development")          # explicit opt-out wins over the host
    assert not auth.is_production()
    clean_env.setenv("FARMROUTE_ENV", "Production")
    assert auth.is_production()


def test_startup_check_ignores_development(clean_env):
    auth.startup_check()                                      # no ADMIN_TOKEN, not production: allowed


def test_startup_check_refuses_production_without_admin_token(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    with pytest.raises(RuntimeError, match="ADMIN_TOKEN is not set"):
        auth.startup_check()


def test_startup_check_refuses_admin_auth_off_in_production(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    clean_env.setenv("ADMIN_TOKEN", "a-long-random-admin-token")
    clean_env.setenv("ADMIN_AUTH", "off")
    with pytest.raises(RuntimeError, match="ADMIN_AUTH=off"):
        auth.startup_check()


def test_startup_check_refuses_short_sensor_keys_in_production(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    clean_env.setenv("ADMIN_TOKEN", "a-long-random-admin-token")
    clean_env.setenv("SENSOR_KEYS", "room=short")
    with pytest.raises(RuntimeError, match="room"):
        auth.startup_check()


def test_startup_check_passes_when_production_is_configured(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    clean_env.setenv("ADMIN_TOKEN", "a-long-random-admin-token")
    clean_env.setenv("SENSOR_KEYS", f"room={ROOM_KEY}")
    auth.startup_check()


# ---------------------------------------------------------------- the guard fails closed in production
def test_guard_503_in_production_without_token_even_if_set_up_later(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    assert _status(auth.admin_guard, _req("/farmers")) == 503
    clean_env.setenv("ADMIN_TOKEN", "a-long-random-admin-token")
    clean_env.setenv("ADMIN_AUTH", "off")
    assert _status(auth.admin_guard, _req("/farmers")) == 503


def test_guard_still_lets_public_and_farmer_paths_through(clean_env):
    clean_env.setenv("FARMROUTE_ENV", "production")
    assert _status(auth.admin_guard, _req("/health")) is None
    assert _status(auth.admin_guard, _req("/farmer/login")) is None


def test_guard_development_behaviour_is_unchanged(clean_env):
    assert _status(auth.admin_guard, _req("/farmers")) is None                         # open: local development
    clean_env.setenv("ADMIN_TOKEN", "admin-secret")
    assert _status(auth.admin_guard, _req("/farmers")) == 401
    assert _status(auth.admin_guard, _req("/farmers", "wrong")) == 401
    assert _status(auth.admin_guard, _req("/farmers", "admin-secret")) is None
    clean_env.setenv("ADMIN_AUTH", "off")
    assert _status(auth.admin_guard, _req("/farmers")) is None


# ---------------------------------------------------------------- per-device sensor keys
def _sensors_env(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "admin-secret")
    monkeypatch.setenv("SENSOR_KEYS", f"room={ROOM_KEY}, 4:2={VEHICLE_KEY} ,broken, =x")


def test_sensor_keys_parse_and_skip_malformed(clean_env):
    _sensors_env(clean_env)
    assert auth.sensor_keys() == {"room": ROOM_KEY, "4:2": VEHICLE_KEY}


def test_device_key_passes_the_guard_only_on_the_sensor_route(clean_env):
    _sensors_env(clean_env)
    assert _status(auth.admin_guard, _req(auth.SENSOR_PATH, ROOM_KEY)) is None
    assert _status(auth.admin_guard, _req("/farmers", ROOM_KEY)) == 401                # cannot read data
    assert _status(auth.admin_guard, _req("/plan/compute", ROOM_KEY)) == 401           # cannot change plans
    assert _status(auth.admin_guard, _req(auth.SENSOR_PATH, "not-a-key")) == 401
    assert _status(auth.admin_guard, _req(auth.SENSOR_PATH)) == 401


def test_device_key_is_bound_to_its_own_pool(clean_env):
    _sensors_env(clean_env)
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, ROOM_KEY), "room") is None
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, ROOM_KEY), "4:2") == 403      # room key, vehicle pool
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, VEHICLE_KEY), "room") == 403
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, VEHICLE_KEY), "4:2") is None
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, VEHICLE_KEY), "9:9") == 403   # unknown pool
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH), "room") == 403


def test_admin_token_still_works_on_the_sensor_route_for_operator_tools(clean_env):
    _sensors_env(clean_env)
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH, "admin-secret"), "room") is None


def test_sensor_route_is_open_on_an_open_dev_backend_but_never_in_production(clean_env):
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH), "room") is None
    clean_env.setenv("FARMROUTE_ENV", "production")
    assert _status(auth.authorize_sensor, _req(auth.SENSOR_PATH), "room") == 503


# ---------------------------------------------------------------- through the real app (no database needed: these answer first)
def test_app_fails_closed_in_production_without_a_token(clean_env):
    from fastapi.testclient import TestClient
    import main
    clean_env.setenv("FARMROUTE_ENV", "production")
    c = TestClient(main.app)                                   # no `with`: skip the startup hook
    assert c.get("/farmers").status_code == 503
    assert c.post(auth.SENSOR_PATH, json={"pool_id": "room", "temperature": 5, "humidity": 50, "timestamp": 1}).status_code == 503


def test_app_rejects_a_device_key_used_for_the_wrong_pool_or_route(clean_env):
    from fastapi.testclient import TestClient
    import main
    _sensors_env(clean_env)
    c = TestClient(main.app)
    hdr = {"Authorization": f"Bearer {ROOM_KEY}"}
    body = {"pool_id": "4:2", "temperature": 5.0, "humidity": 50.0, "timestamp": 1.0}
    assert c.post(auth.SENSOR_PATH, json=body, headers=hdr).status_code == 403          # room key, vehicle pool
    assert c.get("/farmers", headers=hdr).status_code == 401                             # device key reads nothing
