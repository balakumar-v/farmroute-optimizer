"""Explainable optimization (explain.py + GET /plan/{id}/explain): every reason comes from the stored plan."""
import contextlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient

import explain
import main
from test_advisor import _plan


@pytest.fixture(scope="module")
def plan():
    return _plan()


@pytest.fixture(scope="module")
def stuck_plan():
    """Seed 3 without its only refrigerated truck: some farmers need cold chain and cannot be served."""
    return _plan(seed=3, drop_vehicle=2)


def test_every_farmer_gets_a_status_and_reasons(plan):
    out = explain.explain_plan(plan)
    assert len(out["farmers"]) == len(plan["input_snapshot"]["farmers"])
    s = out["summary"]
    assert s["hauled"] + s["farmgate"] + s["unserved"] == s["farmers"]
    for e in out["farmers"]:
        assert e["status"] in ("hauled", "farmgate", "unserved") and e["headline"] and e["reasons"]


def test_hauled_farmer_reasons_match_the_pool(plan):
    out = explain.explain_plan(plan)
    pools = plan["integrated_logistics_optimization"]["pools"]
    e = next(x for x in out["farmers"] if x["status"] == "hauled")
    pool = next(p for p in pools if e["farmer_id"] in p["farmer_ids"])
    topics = {r["topic"]: r["text"] for r in e["reasons"]}
    assert f"{pool['total_qty_kg']:,.0f} kg" in topics["vehicle"]
    assert all(f"Mandi {m}" in topics["market"] for m in pool["markets_used"])
    assert "economics" in topics


def test_farmgate_farmer_is_explained_by_price_not_by_a_truck(plan):
    e = next(x for x in explain.explain_plan(plan)["farmers"] if x["status"] == "farmgate")
    assert not e["needs_operator"]
    assert any("doorstep" in r["text"] for r in e["reasons"])


def test_unserved_is_escalated_with_the_real_constraint(stuck_plan):
    out = explain.explain_plan(stuck_plan)
    pools = stuck_plan["integrated_logistics_optimization"]["pools"]
    assert out["summary"]["unserved"] > 0 and out["needs_operator"]
    for n in out["needs_operator"]:
        assert n["reason"] == pools[n["pool"]]["no_truck_reason"]
    e = next(x for x in out["farmers"] if x["status"] == "unserved")
    assert e["needs_operator"]
    assert any(r["topic"] == "escalation" for r in e["reasons"])
    assert out["refrigeration"]["refrigerated_vehicles"] == 0 and out["refrigeration"]["unserved"] > 0


def test_strategy_margin_is_chosen_minus_runner_up(plan):
    st = explain.explain_plan(plan)["summary"]["strategy"]
    assert st["chosen_value_inr"] - st["runner_up"]["value_inr"] == pytest.approx(st["margin_inr"])
    assert st["margin_inr"] >= -1e-6


def test_changes_name_the_removed_vehicle(plan):
    new = _plan(drop_vehicle=2)
    ch = explain.explain_plan(new, old_plan=plan)["changes"]
    assert any(c["kind"] == "vehicle_removed" and c["id"] == 2 for c in ch["inputs"])
    moved = [c for c in ch["changed"] if c["before"]["vehicle_id"] == 2]
    assert moved and all("left the fleet" in c["cause"] for c in moved)


def test_same_plan_has_no_changes(plan):
    ch = explain.explain_plan(plan, old_plan=plan)["changes"]
    assert ch["farmers_changed"] == 0 and ch["inputs"] == []


def test_single_farmer_filter(plan):
    fid = plan["input_snapshot"]["farmers"][3]["id"]
    out = explain.explain_plan(plan, farmer_id=fid)
    assert [e["farmer_id"] for e in out["farmers"]] == [fid]
    with pytest.raises(KeyError):
        explain.explain_plan(plan, farmer_id=99999)


# ---- the HTTP endpoint (no database: get_plan and the previous-plan lookup are faked)
class _Conn:
    def __init__(self, prev):
        self.prev = prev

    def execute(self, *_a, **_k):
        prev = self.prev

        class R:
            def fetchone(self_inner):
                return {"id": prev} if prev is not None else None
        return R()


@pytest.fixture
def client(monkeypatch, plan):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("ADMIN_AUTH", "off")
    plans = {2: plan, 1: _plan(drop_vehicle=2)}

    def fake_get_plan(pid):
        if pid not in plans:
            raise main.HTTPException(404, f"No plan run with id {pid}")
        return plans[pid]

    @contextlib.contextmanager
    def conn():
        yield _Conn(1)

    monkeypatch.setattr(main, "get_plan", fake_get_plan)
    monkeypatch.setattr(main, "get_conn", conn)
    return TestClient(main.app)


def test_endpoint_defaults_to_the_previous_plan(client):
    r = client.get("/plan/2/explain")
    assert r.status_code == 200
    body = r.json()
    assert body["compared_with_plan_id"] == 1 and body["changes"]["farmers_changed"] >= 0
    assert body["summary"]["farmers"] == 40


def test_endpoint_farmer_filter_and_404(client):
    assert len(client.get("/plan/2/explain?farmer_id=0").json()["farmers"]) == 1
    assert client.get("/plan/2/explain?farmer_id=99999").status_code == 404
    assert client.get("/plan/77/explain").status_code == 404


# ---- against a real Postgres (skipped without DATABASE_URL)
@pytest.mark.skipif(not __import__("os").environ.get("DATABASE_URL"), reason="needs DATABASE_URL (a Postgres)")
def test_explain_endpoint_with_a_real_database():
    from collections import Counter
    from logistics_lib_v2 import generate_scenario_v2
    farmers, fleet, markets = generate_scenario_v2(n_farmers=30, n_markets=3, seed=4)
    with TestClient(main.app) as c:
        c.post("/reset")
        for f in farmers:
            c.post("/farmers", json={k: getattr(f, k) for k in ("lat", "lng", "crop", "qty_kg", "ready_hr", "deadline_hr")})
        for t, n in Counter(v.type_name for v in fleet).items():
            c.post("/vehicles", json={"type_name": t, "count": n})
        for m in markets:
            c.post("/markets", json={"lat": m.lat, "lng": m.lng, "price": m.price, "capacity_kg": m.capacity_kg})
        first = c.post("/plan/compute?road_distances=false").json()["id"]
        assert c.get(f"/plan/{first}/explain").json()["compared_with_plan_id"] is None
        second = c.post("/plan/compute?road_distances=false").json()["id"]
        body = c.get(f"/plan/{second}/explain").json()
        assert body["compared_with_plan_id"] == first and body["changes"] is not None
        assert body["summary"]["farmers"] == 30
        fid = body["farmers"][0]["farmer_id"]
        one = c.get(f"/plan/{second}/explain?farmer_id={fid}").json()
        assert [e["farmer_id"] for e in one["farmers"]] == [fid]
        assert c.get(f"/plan/{second}/explain?farmer_id=99999999").status_code == 404
