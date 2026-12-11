"""FPO logistics copilot answers (copilot.py): readable text, a reason for every farmer who is not on a vehicle, and no
raw data dumps. Pure functions over stored plans, so no database and no network."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import advisor
import copilot
import explain
import ilo_v3 as V
from algorithms_v2 import summarize
from baselines_v3 import FARMGATE_DISCOUNT, run_farmgate_baseline_v2, summarize_with_farmgate
from logistics_lib_v2 import generate_scenario_v2
from test_advisor import _plan


@pytest.fixture(scope="module")
def plan():
    return _plan()


@pytest.fixture(scope="module")
def stuck_plan():
    """Seed 3 without its only refrigerated truck: some farmers cannot be served, others sell at the farm gate."""
    return _plan(seed=3, drop_vehicle=2)


def _strings(result):
    """Every piece of text the console would show for an answer."""
    out = [result["answer"]]

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
    walk(result["sections"])
    return out


def _plan_with_extra_reefer(seed=3, drop_vehicle=2):
    """The stuck plan re-optimised with one extra refrigerated vehicle, shaped like main.py's scenario plan."""
    farmers, fleet, markets = generate_scenario_v2(n_farmers=40, n_markets=3, seed=seed)
    fleet = [v for v in fleet if v.id != drop_vehicle]
    reefer = copy.deepcopy(next(v for v in generate_scenario_v2(n_farmers=40, n_markets=3, seed=seed)[1] if v.refrigerated))
    reefer.id = max(v.id for v in fleet) + 1
    fleet.append(reefer)
    res, meta = V.run_ilo_v3(farmers, copy.deepcopy(fleet), markets, return_meta=True)
    fg = run_farmgate_baseline_v2(farmers, markets)
    plan = {
        "input_snapshot": {
            "farmers": [f.__dict__ for f in farmers],
            "fleet": [{"id": v.id, "type_name": v.type_name, "capacity_kg": v.capacity_kg, "refrigerated": v.refrigerated,
                       "fixed_cost": v.fixed_cost, "per_km_cost": v.per_km_cost} for v in fleet],
            "markets": [{"id": m.id, "lat": m.lat, "lng": m.lng, "price": m.price, "capacity_kg": m.capacity_kg} for m in markets]},
        "integrated_logistics_optimization": {"pools": res, "summary": summarize_with_farmgate(res, farmers, markets, len(fleet))},
        "realistic_baselines": {"assumptions": {"farmgate_discount": FARMGATE_DISCOUNT}, "ilo_meta": meta,
                                "farmgate_only": {"pools": fg, "summary": summarize_with_farmgate(fg, farmers, markets, len(fleet))}},
    }
    return json.loads(json.dumps(plan)), reefer


# ------------------------------------------------------------------------------------------------ routing
@pytest.mark.parametrize("question,expected", [
    ("Why are 15 farmers not assigned vehicles?", ("get_plan_summary", None)),
    ("Why were some farmers left out of the plan?", ("get_plan_summary", None)),
    ("What happens if I add another refrigerated vehicle?", ("simulate_reefer_vehicle", None)),
    ("what if we buy one more truck", ("simulate_reefer_vehicle", None)),
    ("Why is farmer 9 not assigned?", ("get_farmer_status", 9)),
    ("status of farmer #12", ("get_farmer_status", 12)),
    ("How much will farmer 4 be paid?", ("get_payout_details", 4)),
    ("estimated payouts", ("get_payout_details", None)),
    ("Any sensor alerts on the vehicles?", ("get_sensor_incidents", None)),
    ("compare with the previous plan", ("compare_plans", None)),
    ("tell me a joke", (None, None)),
])
def test_route_picks_the_right_lookup(question, expected):
    assert copilot.route(question) == expected


def test_a_truck_question_adds_a_refrigerated_truck_otherwise_a_van():
    assert copilot.reefer_for("what if I add a refrigerated truck")["type_name"] == "reefer_2t"
    assert copilot.reefer_for("what if I add another refrigerated vehicle")["type_name"] == "reefer_van"


# ------------------------------------------------------------------------------------------------ not on a vehicle
def test_every_unassigned_farmer_has_a_reason(stuck_plan):
    out = copilot.plan_summary(stuck_plan, 7)
    ex = explain.explain_plan(stuck_plan)
    expected = {e["farmer_id"] for e in ex["farmers"] if e["status"] != "hauled"}
    groups = next(s for s in out["sections"] if s["kind"] == "reasons")["groups"]
    listed = {f["id"]: f for g in groups for f in g["farmers"]}
    assert set(listed) == expected and expected
    assert all(f["why"].strip() for f in listed.values())
    assert out["tool"]["unassigned_count"] == len(expected)
    assert {x["farmer_id"] for x in out["tool"]["unassigned_farmers"]} == expected


def test_farm_gate_farmers_are_explained_by_price_not_left_blank(stuck_plan):
    groups = next(s for s in copilot.plan_summary(stuck_plan, 7)["sections"] if s["kind"] == "reasons")["groups"]
    gate = [g for g in groups if g["title"].startswith("Sold at the farm gate")]
    assert gate and all("doorstep" in f["why"] for f in gate[0]["farmers"])
    assert "specific reason" not in json.dumps(groups)


def test_no_truck_farmers_get_the_real_constraint_and_come_first(stuck_plan):
    groups = next(s for s in copilot.plan_summary(stuck_plan, 7)["sections"] if s["kind"] == "reasons")["groups"]
    assert groups[0]["tone"] == "warn"
    pools = stuck_plan["integrated_logistics_optimization"]["pools"]
    reasons = {p["no_truck_reason"] for p in pools if p["vehicle_id"] is None and p.get("no_truck_reason")}
    for g in groups:
        if g["tone"] == "warn":
            assert all(f["why"] in reasons for f in g["farmers"])


def test_summary_when_everyone_has_a_vehicle_says_so():
    plan = _plan(seed=1, n=6)
    out = copilot.plan_summary(plan, 1)
    ex = explain.explain_plan(plan)
    if ex["summary"]["farmgate"] + ex["summary"]["unserved"] == 0:
        assert "nobody is unassigned" in out["answer"]
        assert not any(s["kind"] == "reasons" for s in out["sections"])


# ------------------------------------------------------------------------------------------------ readable, never raw
def test_answers_are_prose_not_dumped_data(plan, stuck_plan):
    results = [copilot.plan_summary(plan, 1), copilot.plan_summary(stuck_plan, 2), copilot.farmer_status(plan, 1, 3),
               copilot.farmer_status(stuck_plan, 2, 14), copilot.compare(plan, stuck_plan, 1, 2), copilot.payouts(plan, 1),
               copilot.payouts(plan, 1, 3), copilot.incidents([], 1)]
    for r in results:
        for text in _strings(r):
            assert not re.search(r"[{}]|\bNone\b|\bnan\b|total_[a-z_]+|net_return|_kg\b", text), text
        assert len(r["answer"]) < 600


# ------------------------------------------------------------------------------------------------ one farmer
def test_farmer_status_for_each_outcome(plan, stuck_plan):
    ex = explain.explain_plan(stuck_plan)
    by = {}
    for e in ex["farmers"]:
        by.setdefault(e["status"], e)
    hauled = copilot.farmer_status(stuck_plan, 2, by["hauled"]["farmer_id"])
    assert hauled["tool"]["allocation"]["vehicle_id"] is not None and "on a vehicle" in hauled["answer"]
    gate = copilot.farmer_status(stuck_plan, 2, by["farmgate"]["farmer_id"])
    assert gate["tool"]["allocation"] is None and "farm gate" in gate["answer"] and "doorstep" in gate["answer"]
    stuck = copilot.farmer_status(stuck_plan, 2, by["unserved"]["farmer_id"])
    assert stuck["tool"]["allocation"] is None and "got no truck" in stuck["answer"]
    assert stuck["tool"]["unassigned_reason"]
    missing = copilot.farmer_status(plan, 1, 9999)
    assert "not in plan" in missing["answer"] and missing["tool"]["farmer"] is None


# ------------------------------------------------------------------------------------------------ plans and money
def test_compare_explains_what_changed_in_words(plan):
    old = _plan(seed=3)
    new = _plan(seed=3, drop_vehicle=2)
    out = copilot.compare(old, new, 4, 5)
    assert "Plan 5 against plan 4" in out["answer"]
    table = next(s for s in out["sections"] if s["kind"] == "table" and s.get("title") == "What changed in the numbers")
    assert table["rows"] and all(len(r) == 4 for r in table["rows"])
    inputs = next(s for s in out["sections"] if s.get("title") == "What changed in the inputs")
    assert any("Vehicle 2" in t and "no longer" in t for t in inputs["items"])
    assert out["tool"]["diff"]


def test_compare_of_identical_plans_says_nothing_changed(plan):
    out = copilot.compare(plan, plan, 1, 2)
    assert "identical" in out["answer"] and out["tool"]["diff"] == {}


def test_payouts_match_the_stored_statements(plan):
    stm = advisor.payout_statements(plan)
    out = copilot.payouts(plan, 1)
    assert out["tool"]["estimated_total"] == pytest.approx(stm["total_inr"])
    assert f"{len(stm['statements'])} farmers" in out["answer"]
    one = copilot.payouts(plan, 1, 3)
    assert f"Rs {stm['statements'][3]['total_inr']:,.0f}" in one["answer"]
    assert "not in plan" in copilot.payouts(plan, 1, 9999)["answer"]


def test_incidents_are_listed_by_vehicle_in_words():
    items = [{"vehicle_id": 2, "severity": "critical", "kind": "temp_excursion",
              "details": {"explanation": "Temperature 34 C is above the 25 C limit for tomato."}}]
    out = copilot.incidents(items, 3)
    assert "1 active cold-chain incident, 1 of them critical" in out["answer"]
    assert "Vehicle 2" in out["sections"][0]["items"][0] and "34 C" in out["sections"][0]["items"][0]
    assert "no active" in copilot.incidents([], 3)["answer"]


# ------------------------------------------------------------------------------------------------ what if
def test_extra_refrigerated_vehicle_scenario_is_explained_and_read_only(stuck_plan):
    scen, reefer = _plan_with_extra_reefer()
    vehicle = {"type_name": reefer.type_name, "capacity_kg": reefer.capacity_kg, "fixed_cost": reefer.fixed_cost,
               "per_km_cost": reefer.per_km_cost}
    before = json.dumps(stuck_plan, sort_keys=True)
    out = copilot.scenario(stuck_plan, 7, scen, vehicle, reefer.id)
    assert json.dumps(stuck_plan, sort_keys=True) == before          # the saved plan is never edited
    gained = set(copilot.hauled_ids(scen)) - set(copilot.hauled_ids(stuck_plan))
    assert out["tool"]["simulation_saved"] is False
    assert set(out["tool"]["farmers_gaining_a_vehicle"]) == gained
    assert "simulation only" in out["answer"]
    if gained:
        assert f"{len(gained)} more farmer" in out["answer"]
        lst = next(s for s in out["sections"] if s.get("title") == "Farmers who would now get a vehicle")
        assert len(lst["items"]) == min(len(gained), 12)
    for text in _strings(out):
        assert not re.search(r"[{}]|\bNone\b|metric_diff", text), text
    table = next(s for s in out["sections"] if s["kind"] == "table")
    for row in table["rows"]:
        if row[0] in ("Vehicles used", "Pools formed"):          # how a plan is built is neither better nor worse
            assert "better" not in row[3] and "worse" not in row[3]


def test_scenario_that_changes_nothing_says_why(plan):
    out = copilot.scenario(plan, 1, copy.deepcopy(plan), {"type_name": "reefer_van", "capacity_kg": 1000, "fixed_cost": 1300,
                                                         "per_km_cost": 21}, 999)
    assert "would not use it" in out["answer"] and out["tool"]["metric_diff"] == {}


# ------------------------------------------------------------------------------------------------ how many vehicles
@pytest.mark.parametrize("q,n", [
    ("What will happen if we add 2 refrigerated vehicles", 2),
    ("what if we add two more trucks", 2),
    ("what if I add another refrigerated vehicle", 1),
    ("what if we add three 2-tonne refrigerated trucks", 3),
    ("what if we add a couple of reefer vans", 2),
    ("what if we buy 50 trucks", copilot.MAX_WHATIF_VEHICLES),
    ("what if we add a refrigerated van", 1),
])
def test_what_if_reads_how_many_vehicles(q, n):
    assert copilot.route(q) == ("simulate_reefer_vehicle", None)
    assert copilot.reefer_for(q)["count"] == n


def test_two_vehicle_scenario_is_worded_for_two():
    scen, reefer = _plan_with_extra_reefer()
    vehicle = {"type_name": reefer.type_name, "capacity_kg": reefer.capacity_kg, "fixed_cost": reefer.fixed_cost,
               "per_km_cost": reefer.per_km_cost, "count": 2}
    out = copilot.scenario(_plan(seed=3, drop_vehicle=2), 7, scen, vehicle, [reefer.id, reefer.id + 1])
    assert "two refrigerated" in out["answer"] and out["tool"]["vehicles_added"] == 2
