"""Cold-chain watch (coldchain.py): per-vehicle temperature incidents on the published plan, and the operator's decisions.
Pure-logic tests run anywhere; the endpoint tests need a Postgres (DATABASE_URL)."""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import chat_llm
import coldchain as cc
from database import get_conn
from test_advisor import _plan
from test_change_requests import (_anon, _as, _fresh_rate_limit, api, llm, _reply)  # noqa: F401  (fixtures)

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs DATABASE_URL (a Postgres)")


def R(t, temp):
    return {"received_at": float(t), "temperature": float(temp)}


# ---------------------------------------------------------------- reading a sensor (pure, hand-computed)
def test_excursion_exposure_is_degree_hours_over_the_limit():
    # limit 13: 14 -> 16 over 60 s (avg excess 2), 16 -> 16 over 60 s (excess 3), then 10 s of the last value held (excess 3)
    a = cc.analyse_readings([R(0, 14), R(60, 16), R(120, 16)], 13.0, now=130.0)
    assert a["status"] == "excursion" and a["latest"]["temp_c"] == 16.0
    assert a["degree_hours"] == pytest.approx((60 * 2 + 60 * 3 + 10 * 3) / 3600, abs=0.005)
    assert a["minutes_above_limit"] == pytest.approx(130 / 60, abs=0.05) and a["peak_c"] == 16.0


def test_a_first_hot_reading_is_described_plainly_not_as_zero_minutes():
    a = cc.analyse_readings([R(0, 17), R(1, 17)], 13.0, now=2.0)
    a["limit_c"] = 13.0
    text = cc.explain(a, LOAD, "tomato")
    assert "under a minute" in text and "negligible" in text and "0 minutes" not in text


def test_at_the_limit_is_ok_and_one_tenth_over_is_not():
    assert cc.analyse_readings([R(0, 13), R(10, 13)], 13.0, now=12)["status"] == "ok"
    assert cc.analyse_readings([R(0, 13), R(10, 13.1)], 13.0, now=12)["status"] == "excursion"


def test_a_silent_sensor_is_unknown_never_ok():
    a = cc.analyse_readings([R(0, 8), R(60, 8)], 13.0, now=60 + cc.STALE_S + 1)
    assert a["status"] == "stale" and a["latest"]["age_s"] > cc.STALE_S
    assert cc.analyse_readings([R(0, 8), R(60, 8)], 13.0, now=60 + cc.STALE_S - 1)["status"] == "ok"


def test_a_gap_is_unobserved_time_not_safe_time_and_not_exposure():
    a = cc.analyse_readings([R(0, 20), R(1000, 20)], 13.0, now=1001.0)
    assert a["unobserved_minutes"] == pytest.approx(1000 / 60, abs=0.1)
    assert a["degree_hours"] == pytest.approx(1 * 7 / 3600, abs=0.002), "only the 1 s tail after the last reading counts"


def test_an_impossible_value_is_a_sensor_fault_not_a_temperature():
    a = cc.analyse_readings([R(0, 8), R(10, 200.0)], 13.0, now=11)
    assert a["status"] == "sensor_fault" and a["invalid_readings"] == 1
    assert a["peak_c"] == 8.0, "the impossible value never counts as the peak"


def test_no_readings_is_no_data():
    assert cc.analyse_readings([], 13.0, now=1)["status"] == "no_data"


LOAD = {"vehicle_id": 3, "type": "truck_2t", "refrigerated": True, "capacity_kg": 2000.0, "kg": 600.0, "crops": ["spinach", "tomato"],
        "needs_refrigeration": True, "markets": [1],
        "farmers": [{"farmer_id": 5, "crop": "tomato", "qty_kg": 400.0}, {"farmer_id": 9, "crop": "spinach", "qty_kg": 200.0}]}


def test_severity_follows_the_two_thresholds():
    base = {"status": "excursion", "limit_c": 13.0, "degree_hours": 0.1, "latest": {"temp_c": 14.0}}
    assert cc.severity_of(base, LOAD) == "warning"
    assert cc.severity_of({**base, "latest": {"temp_c": 16.0}}, LOAD) == "critical"          # 3 C over
    assert cc.severity_of({**base, "degree_hours": 1.0}, LOAD) == "critical"                 # 1 degree-hour
    assert cc.severity_of({"status": "stale", "limit_c": 13.0, "latest": {"temp_c": 8.0}}, LOAD) == "critical"   # needs cold: unknown is serious
    assert cc.severity_of({"status": "stale", "limit_c": 30.0, "latest": {"temp_c": 20.0}}, {**LOAD, "needs_refrigeration": False}) == "warning"


def test_the_vehicle_limit_is_the_strictest_crop_on_board():
    limits = {"tomato": {"max_c": 13.0}, "spinach": {"max_c": 6.0}}
    assert cc.limit_for(LOAD, limits) == (6.0, "spinach")


def test_a_stale_incident_never_tells_the_operator_it_is_safe():
    a = cc.analyse_readings([R(0, 8)], 6.0, now=2000.0)
    a["limit_c"] = 6.0
    text = cc.explain(a, LOAD, "spinach")
    assert "unknown" in text and "not being assumed safe" in text
    ids = [r["id"] for r in cc.recommend(a, LOAD, [], "critical")]
    assert ids[0] == "manual_check" and "deliver_first" in ids


def test_move_to_a_refrigerated_vehicle_is_offered_only_when_it_helps():
    hot = {"status": "excursion", "limit_c": 6.0, "degree_hours": 0.0, "latest": {"temp_c": 7.0}}
    assert "move_to_reefer" not in [r["id"] for r in cc.recommend(hot, LOAD, [4], "warning")]     # reefer, mild: fix it in place
    assert "move_to_reefer" in [r["id"] for r in cc.recommend(hot, LOAD, [4], "critical")]
    assert "move_to_reefer" in [r["id"] for r in cc.recommend(hot, {**LOAD, "refrigerated": False}, [4], "warning")]
    assert "move_to_reefer" not in [r["id"] for r in cc.recommend(hot, {**LOAD, "refrigerated": False}, [], "critical")]


def test_vehicle_loads_list_every_hauled_farmer_exactly_once():
    plan = _plan()
    loads, idle, hired = cc.vehicle_loads(plan)
    pools = plan["integrated_logistics_optimization"]["pools"]
    hauled = {f for p in pools if p.get("vehicle_id") is not None and not p.get("sold_at_farmgate") and not p.get("withheld")
              and not p.get("spot_hire") for f in p["farmer_ids"]}
    on_vehicles = [f["farmer_id"] for L in loads.values() for f in L["farmers"]]
    assert sorted(on_vehicles) == sorted(hauled) and len(on_vehicles) == len(set(on_vehicles))
    assert not set(idle) & set(loads) and isinstance(hired, int)


# ---------------------------------------------------------------- the optional AI summary may not invent numbers
FACTS = {"problem": "excursion", "limit_c": 6.0, "latest_temp_c": 9.5, "minutes_above_limit": 42.0, "load_kg": 600}


def test_summary_is_refused_when_it_uses_a_number_that_is_not_in_the_facts(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k"); monkeypatch.setenv("OPENROUTER_MODEL", "m")
    monkeypatch.setattr(chat_llm, "_post", lambda p: _reply("The load is at 9.5 C, 3.5 C over the 6 C limit."))
    with pytest.raises(chat_llm.LLMUnavailable, match="number"):        # 3.5 was computed by the model, not given
        chat_llm.summarize_incident(FACTS)
    monkeypatch.setattr(chat_llm, "_post", lambda p: _reply("The load of 600 kg is at 9.5 C against a 6 C limit. Check the unit first."))
    assert "9.5 C" in chat_llm.summarize_incident(FACTS)


def test_summary_without_a_configured_model_is_unavailable(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(chat_llm.LLMUnavailable):
        chat_llm.summarize_incident(FACTS)


# ---------------------------------------------------------------- endpoints
_schema_ready = False


@pytest.fixture(autouse=True)
def _clean():
    global _schema_ready
    if os.environ.get("DATABASE_URL"):
        if not _schema_ready:           # the app creates the tables when it starts; a pure test may run before that
            from database import init_db
            init_db()
            _schema_ready = True
        with get_conn() as conn:
            conn.execute("TRUNCATE cold_chain_incidents, cold_chain_incident_events RESTART IDENTITY")
            conn.execute("DELETE FROM sensor_readings WHERE pool_id ~ '^[0-9]+:[0-9]+$'")
            conn.execute("DELETE FROM cold_chain_limits")
            conn.commit()
    cc._LOADS_CACHE.clear()
    yield


def _setup(api):
    import main
    pid = api.get("/published").json()["plan_id"]
    loads, idle, hired = cc.vehicle_loads(main.get_plan(pid))
    return pid, loads


def _put(pid, vid, temp, ago=0.0, n=1, step=30.0):
    """Insert n readings ending `ago` seconds ago, `step` seconds apart (newest last)."""
    now = time.time()
    with get_conn() as conn:
        for i in range(n):
            conn.execute("INSERT INTO sensor_readings (pool_id, temperature, humidity, timestamp, received_at) VALUES (%s, %s, 50, 0, %s)",
                         (f"{pid}:{vid}", temp, now - ago - (n - 1 - i) * step))
        conn.commit()


def _hot(loads, vid):
    """A temperature clearly over the limit of the vehicle's strictest crop."""
    return cc.limit_for(loads[vid], {c: {"max_c": cc.DEFAULT_LIMITS_C.get(c, cc.FALLBACK_LIMIT_C)} for c in loads[vid]["crops"]})[0] + 4.0


@needs_db
def test_a_hot_reading_opens_one_incident_with_the_affected_farmers_and_actions(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    _put(pid, vid, _hot(loads, vid), n=4)
    out = api.post("/coldchain/scan").json()
    item = next(v for v in out["vehicles"] if v["vehicle_id"] == vid)
    assert item["status"] == "excursion" and item["incident_id"]
    inc = api.get(f"/coldchain/incidents/{item['incident_id']}").json()
    assert (inc["kind"], inc["status"], inc["vehicle_id"]) == ("excursion", "open", vid)
    assert inc["farmer_ids"] == sorted({f["farmer_id"] for f in loads[vid]["farmers"]})
    d = inc["details"]
    assert d["degree_hours"] > 0 and d["latest"]["temp_c"] == pytest.approx(_hot(loads, vid), abs=0.1) and d["recommendations"]
    assert [e["action"] for e in inc["events"]] == ["detected"]
    api.post("/coldchain/scan"); api.post("/coldchain/scan")
    assert len(api.get("/coldchain/incidents").json()["incidents"]) == 1, "scanning again must not duplicate it"


@needs_db
def test_a_sensor_that_stops_reporting_is_escalated_as_unknown_and_closes_itself_when_it_returns(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    _put(pid, vid, 2.0, ago=cc.STALE_S + 120, n=3)                       # cold and fine... then silence
    inc = api.get("/coldchain/incidents").json()["incidents"]
    assert inc == [], "nothing has scanned yet"
    ov = api.get("/coldchain/overview").json()
    item = next(v for v in ov["vehicles"] if v["vehicle_id"] == vid)
    assert item["status"] == "stale" and item["incident_id"]
    inc = api.get(f"/coldchain/incidents/{item['incident_id']}").json()
    assert inc["kind"] == "stale_sensor" and "not being assumed safe" in inc["details"]["explanation"]
    assert inc["severity"] in ("warning", "critical") and inc["details"]["recommendations"][0]["id"] == "manual_check"
    # the sensor comes back: a normal reading through the real ingest route
    assert api.post("/sensors/reading", json={"pool_id": f"{pid}:{vid}", "temperature": 2.0, "humidity": 50, "timestamp": 1}).status_code == 200
    again = api.get(f"/coldchain/incidents/{inc['id']}").json()
    assert again["status"] == "resolved" and again["events"][-1]["action"] == "auto_resolved"


@needs_db
def test_a_reading_through_the_ingest_route_is_checked_at_once(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    r = api.post("/sensors/reading", json={"pool_id": f"{pid}:{vid}", "temperature": _hot(loads, vid), "humidity": 50, "timestamp": 1})
    assert r.status_code == 200
    assert [i["vehicle_id"] for i in api.get("/coldchain/incidents?status=open").json()["incidents"]] == [vid]


@needs_db
def test_ingest_never_fails_because_the_check_failed(api, monkeypatch):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    monkeypatch.setattr(cc, "scan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = api.post("/sensors/reading", json={"pool_id": f"{pid}:{vid}", "temperature": 5.0, "humidity": 50, "timestamp": 1})
    assert r.status_code == 200
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM sensor_readings WHERE pool_id = %s", (f"{pid}:{vid}",)).fetchone()["n"] == 1


@needs_db
def test_an_impossible_value_is_a_sensor_fault_incident(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    api.post("/sensors/reading", json={"pool_id": f"{pid}:{vid}", "temperature": 150.0, "humidity": 50, "timestamp": 1})
    inc = api.get("/coldchain/incidents").json()["incidents"]
    assert [(i["kind"], i["vehicle_id"]) for i in inc] == [("sensor_fault", vid)]


@needs_db
def test_a_vehicle_that_never_reported_is_listed_but_is_not_an_incident(api):
    pid, loads = _setup(api)
    ov = api.get("/coldchain/overview").json()
    assert {v["vehicle_id"] for v in ov["vehicles"]} == set(loads)
    assert all(v["status"] == "no_data" and v["incident_id"] is None for v in ov["vehicles"])
    assert api.get("/coldchain/incidents").json()["incidents"] == []
    assert isinstance(ov["hired_trips_unwatched"], int)


@needs_db
def test_the_operator_can_approve_reject_or_escalate_and_every_step_is_kept(api):
    pid, loads = _setup(api)
    v1 = sorted(loads)[0]
    _put(pid, v1, _hot(loads, v1), n=3)
    iid = api.post("/coldchain/scan").json()["opened"][0]
    base = f"/coldchain/incidents/{iid}/decide"
    assert api.post(base, json={"decision": "escalate", "operator": "Meena"}).status_code == 422          # needs a note
    assert api.post(base, json={"decision": "reject", "operator": "Meena"}).status_code == 422            # needs a reason
    assert api.post(base, json={"decision": "reject", "operator": "Meena", "reason_code": "because"}).status_code == 422
    assert api.post(base, json={"decision": "approve", "operator": "  "}).status_code == 422
    assert api.post(base, json={"decision": "approve", "operator": "Meena", "accepted": ["nonsense"]}).status_code == 422
    assert api.post(base, json={"decision": "shrug", "operator": "Meena"}).status_code == 422
    assert api.get(f"/coldchain/incidents/{iid}").json()["status"] == "open", "refused decisions change nothing"
    esc = api.post(base, json={"decision": "escalate", "operator": "Meena", "note": "Asked Ravi, the FPO head, to call the driver"}).json()
    assert esc["status"] == "escalated"
    ok = api.post(base, json={"decision": "approve", "operator": "Ravi", "accepted": ["deliver_first"], "note": "Driver confirmed"}).json()
    assert (ok["status"], ok["decided_by"], ok["details"]["accepted_actions"]) == ("approved", "Ravi", ["deliver_first"])
    assert [(e["actor"], e["action"]) for e in ok["events"]] == [("system", "detected"), ("Meena", "escalate"), ("Ravi", "approve")]
    assert all(e["at"] > 0 for e in ok["events"])
    assert api.post(base, json={"decision": "reject", "operator": "x", "reason_code": "other"}).status_code == 409   # already decided


@needs_db
def test_a_rejected_alarm_is_not_raised_again_straight_away(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    _put(pid, vid, _hot(loads, vid), n=2)
    iid = api.post("/coldchain/scan").json()["opened"][0]
    api.post(f"/coldchain/incidents/{iid}/decide", json={"decision": "reject", "operator": "Meena", "reason_code": "trip_finished"})
    _put(pid, vid, _hot(loads, vid))
    assert api.post("/coldchain/scan").json()["opened"] == []
    assert api.get("/coldchain/incidents?status=rejected").json()["incidents"][0]["reason_code"] == "trip_finished"


@needs_db
def test_the_farmer_on_that_vehicle_sees_a_calm_status_and_nobody_else_does(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    mine = loads[vid]["farmers"][0]["farmer_id"]
    others = [f["farmer_id"] for v, L in loads.items() if v != vid for f in L["farmers"]]
    h, ho = _as(api, mine, consent=False), (_as(api, others[0], consent=False) if others else None)
    assert _anon().get("/farmer/me", headers=h).json()["alert"] is None
    _put(pid, vid, _hot(loads, vid), n=2)
    iid = api.post("/coldchain/scan").json()["opened"][0]
    assert _anon().get("/farmer/me", headers=h).json()["alert"] == {"state": "checking"}
    if ho:
        assert _anon().get("/farmer/me", headers=ho).json()["alert"] is None
    api.post(f"/coldchain/incidents/{iid}/decide", json={"decision": "approve", "operator": "Meena"})
    assert _anon().get("/farmer/me", headers=h).json()["alert"] == {"state": "handled"}
    assert set(_anon().get("/farmer/me", headers=h).json()["alert"]) == {"state"}, "the farmer gets a state, never readings or notes"


@needs_db
def test_the_limits_are_editable_and_change_what_counts_as_hot(api):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    crops = loads[vid]["crops"]
    base = api.get("/coldchain/limits").json()["limits"]
    assert all(base[c]["custom"] is False for c in crops)
    _put(pid, vid, _hot(loads, vid), n=2)
    assert next(v for v in api.get("/coldchain/overview").json()["vehicles"] if v["vehicle_id"] == vid)["status"] == "excursion"
    for c in crops:
        assert api.put("/coldchain/limits", json={"crop": c, "max_c": 40.0}).status_code == 200
    assert next(v for v in api.post("/coldchain/scan").json()["vehicles"] if v["vehicle_id"] == vid)["status"] == "ok"
    for c in crops:
        api.delete(f"/coldchain/limits/{c}")
    assert api.get("/coldchain/limits").json()["limits"][crops[0]]["custom"] is False
    assert api.put("/coldchain/limits", json={"crop": "unobtainium", "max_c": 5}).status_code == 404
    assert api.put("/coldchain/limits", json={"crop": crops[0], "max_c": 500}).status_code == 422


@needs_db
def test_the_ai_summary_is_optional_labelled_and_leaves_the_facts_alone(api, llm):
    pid, loads = _setup(api)
    vid = sorted(loads)[0]
    _put(pid, vid, _hot(loads, vid), n=2)
    iid = api.post("/coldchain/scan").json()["opened"][0]
    facts = cc.summary_facts(api.get(f"/coldchain/incidents/{iid}").json())
    assert "farmer_ids" not in json.dumps(facts) and "farmers_affected" in facts
    lim, temp = facts["limit_c"], facts["latest_temp_c"]
    sent = llm(_reply(f"The load is at {temp:g} C against a {lim:g} C limit. Check the refrigeration unit first."))
    out = api.post(f"/coldchain/incidents/{iid}/summary", json={"operator": "Meena"})
    assert out.status_code == 200 and "Check the refrigeration unit" in out.json()["details"]["ai_summary"]
    assert out.json()["events"][-1]["action"] == "ai_summary" and len(sent) == 1
    assert json.loads(sent[0]["messages"][1]["content"]) == facts, "the model is sent exactly the facts: no farmer ids, names or phones"
    llm(_reply("It is 99.9 C."))
    assert api.post(f"/coldchain/incidents/{iid}/summary", json={"operator": "Meena"}).status_code == 503
    assert api.get(f"/coldchain/incidents/{iid}").json()["details"]["explanation"], "the analysis is there without the AI"


@needs_db
def test_cold_chain_routes_are_for_operators_only(api):
    h = _as(api, 1, consent=False)
    for call in (lambda: _anon().get("/coldchain/incidents", headers=h), lambda: _anon().post("/coldchain/scan", headers=h),
                 lambda: _anon().put("/coldchain/limits", json={"crop": "tomato", "max_c": 9}, headers=h),
                 lambda: _anon().post("/coldchain/incidents/1/decide", json={"decision": "approve", "operator": "x"}, headers=h),
                 lambda: _anon().get("/coldchain/overview")):
        assert call().status_code == 401


@needs_db
def test_scanning_with_no_published_plan_says_so(api):
    pid = api.get("/published").json()["plan_id"]
    api.delete("/published")
    try:
        assert api.post("/coldchain/scan").status_code == 409
    finally:
        assert api.post(f"/plan/{pid}/publish").status_code == 200


# keep this one LAST: /reset empties the shared fixture's farmers and plans
@needs_db
def test_reset_clears_incidents_and_their_history(api):
    pid, loads = _setup(api)
    _put(pid, sorted(loads)[0], 60.0, n=2)
    assert api.post("/coldchain/scan").json()["opened"]
    assert api.post("/reset").status_code == 200
    with get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) AS n FROM cold_chain_incidents").fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM cold_chain_incident_events").fetchone()["n"] == 0
