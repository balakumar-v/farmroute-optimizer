"""
copilot.py -- what the FPO logistics copilot says, written for an operator to read.

Read-only, like explain.py and advisor.py. Nothing here touches the database or the optimizer: main.py fetches the
saved plans, the incidents and (for the what-if) one extra optimizer run, and hands them in. Every sentence is built
from numbers already stored with a plan, so an answer can never disagree with the plan it describes, and no model is
asked to write any of it. (A model is only ever used to pick WHICH lookup a free-text question needs, see route().)

Each builder returns

    {"answer":   one short paragraph an operator can read in a few seconds,
     "sections": a list of blocks the console draws as cards and tables (kinds are listed below),
     "tool":     the machine-readable facts behind the answer (kept for tests and other clients)}

Section kinds (the console renders these; there is no raw JSON on screen):

    {"kind": "metrics", "title", "items": [{"label", "value", "hint"?}]}
    {"kind": "reasons", "title", "groups": [{"title", "tone": "info"|"warn", "detail"?, "farmers": [{"id", "crop", "qty_kg", "why"}]}]}
    {"kind": "table",   "title", "columns": [...], "rows": [[...]], "note"?}
    {"kind": "list",    "title", "tone": "info"|"warn", "items": [str]}
    {"kind": "note",    "tone": "info"|"warn", "text"}
"""
import re

import advisor
import explain
from logistics_lib_v2 import VEHICLE_TYPES

TOOLS = ("get_plan_summary", "get_sensor_incidents", "get_farmer_status", "compare_plans", "get_payout_details",
         "simulate_reefer_vehicle")

# --------------------------------------------------------------------------------------------------- formatting
_LABELS = {  # plan summary key -> (label shown to the operator, unit)
    "net_return": ("Net return from hauled trips", "inr"),
    "net_return_incl_farmgate": ("Farmer value (net return plus farm-gate sales)", "inr"),
    "net_return_per_farmer": ("Net return per farmer", "inr"),
    "net_return_per_farmer_incl_farmgate": ("Farmer value per farmer", "inr"),
    "total_revenue": ("Revenue at the mandis", "inr"),
    "total_transport_cost": ("Transport cost", "inr"),
    "farmgate_revenue": ("Value of produce sold at the farm gate", "inr"),
    "total_qty_kg": ("Total harvest", "kg"),
    "farmgate_kg": ("Sold at the farm gate (not hauled)", "kg"),
    "total_withheld_kg": ("Left out because hauling did not pay", "kg"),
    "total_unserved_no_vehicle_kg": ("Wanted a truck but got none", "kg"),
    "total_unsold_kg": ("Unsold at the mandi", "kg"),
    "total_spoilage_kg": ("Spoilage in transit", "kg"),
    "pct_qty_served": ("Harvest served", "pct"),
    "vehicles_used": ("Vehicles used", "n"),
    "fpo_vehicles_used": ("FPO vehicles used", "n"),
    "vehicle_utilization_pct": ("Share of the fleet dispatched", "pct"),
    "pools_formed": ("Pools formed", "n"),
    "spot_trips": ("Hired (spot) trips", "n"),
}
# the numbers an operator compares between two plans, in the order they are shown
_COMPARE_KEYS = ("net_return_incl_farmgate", "net_return", "total_transport_cost", "total_revenue", "farmgate_kg",
                 "total_unserved_no_vehicle_kg", "total_spoilage_kg", "total_unsold_kg", "pct_qty_served",
                 "vehicles_used", "pools_formed")
# for these, a rise is bad news (shown as such)
# how a plan is built, not how well it does: a rise is neither good nor bad
_NEUTRAL = {"vehicles_used", "fpo_vehicles_used", "pools_formed", "spot_trips"}
_LOWER_IS_BETTER = {"total_transport_cost", "total_unserved_no_vehicle_kg", "total_spoilage_kg", "total_unsold_kg",
                    "farmgate_kg", "total_withheld_kg"}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def fmt_value(value, unit):
    if value is None:
        return "-"
    if unit == "inr":
        return f"Rs {value:,.0f}"
    if unit == "kg":
        return f"{value:,.1f} kg" if abs(value) < 100 else f"{value:,.0f} kg"
    if unit == "pct":
        return f"{value:,.1f}%"
    return f"{value:,.0f}"


def label_for(key):
    if key in _LABELS:
        return _LABELS[key]
    return key.replace("_", " ").capitalize(), "n"


def _signed(value, unit):
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return sign + fmt_value(abs(value), unit)


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _ids(ids, limit=8):
    ids = list(ids)
    shown = ", ".join(f"#{i}" for i in ids[:limit])
    return shown + (f" and {len(ids) - limit} more" if len(ids) > limit else "")


def _summary(plan):
    return (plan.get("integrated_logistics_optimization") or {}).get("summary") or {}


def _pools(plan):
    return (plan.get("integrated_logistics_optimization") or {}).get("pools") or []


def hauled_ids(plan):
    return {int(fid) for p in _pools(plan) if p.get("vehicle_id") is not None for fid in p.get("farmer_ids") or []}


# --------------------------------------------------------------------------------------------------- routing
_SCENARIO = re.compile(r"\b(what if|what happens if|what will happen if|add(ing)?|extra|another|additional|new|buy|hire|more)\b")
_VEHICLE = re.compile(r"\b(vehicles?|trucks?|vans?|reefers?|refrigerat\w*|lorry|lorries)\b")
_FARMER = re.compile(r"\bfarmers?\s*(?:no\.?|number|id)?\s*#?\s*(\d+)\b|#\s*(\d+)\b")
_INCIDENT = ("sensor", "temperature", "temp ", "alert", "incident", "cold chain", "cold-chain", "spoil", "too hot", "dht")
_COMPARE = ("compare", "comparison", "alternative", "previous plan", "last plan", "difference", "differ", " diff", "changed since", "versus", " vs ")
_PAYOUT = ("payout", "payment", "earning", "paid", "pay the", "how much will", "income")
_UNASSIGNED = ("not assigned", "unassigned", "no vehicle", "without a vehicle", "left out", "left behind", "not included",
               "not hauled", "not picked", "not served", "unserved", "capacity", "why are", "why is", "why were", "why was",
               "not on a", "no truck", "didn't get", "did not get", "excluded")


def route(question):
    """(tool, farmer_id) for a free-text question, by plain rules; (None, None) when no rule applies.
    Rules come first because they are predictable and cost nothing. Only an unclear question goes to the model."""
    q = " " + question.lower().strip() + " "
    m = _FARMER.search(q)
    fid = int(m.group(1) or m.group(2)) if m else None
    if _VEHICLE.search(q) and _SCENARIO.search(q):
        return "simulate_reefer_vehicle", None
    if any(k in q for k in _COMPARE):
        return "compare_plans", None
    if any(k in q for k in _PAYOUT) and fid is None:
        return "get_payout_details", None
    if fid is not None:
        return ("get_payout_details", fid) if any(k in q for k in _PAYOUT) else ("get_farmer_status", fid)
    if any(k in q for k in _INCIDENT):
        return "get_sensor_incidents", None
    if any(k in q for k in _UNASSIGNED) or "plan" in q or "summary" in q or "overview" in q:
        return "get_plan_summary", None
    return None, None


_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
                 "a couple of": 2, "a couple": 2, "a pair of": 2, "both": 2}
MAX_WHATIF_VEHICLES = 10   # each extra vehicle is one more optimizer run's worth of fleet; keep the what-if quick
_COUNT = re.compile(
    r"\b(\d+|" + "|".join(sorted((re.escape(w) for w in _NUMBER_WORDS), key=len, reverse=True)) + r")\s+"
    r"(?:(?:more|extra|additional|new|other)\s+)*"
    r"(?:\d+\s*-?\s*(?:t|tonnes?|tons?)\s+)?"
    r"(?:(?:refrigerated|reefer|cold[- ]chain|cold|chilled)\s+)*"
    r"(?:vehicles?|trucks?|vans?|reefers?|lorr(?:y|ies))\b")


def vehicle_count(question):
    """How many vehicles a what-if asks for: 'add 2 refrigerated vehicles' -> 2, 'two more trucks' -> 2, and 1 when no
    number is given ('another reefer'). Capped at MAX_WHATIF_VEHICLES."""
    m = _COUNT.search(question.lower())
    if not m:
        return 1
    tok = m.group(1)
    n = int(tok) if tok.isdigit() else _NUMBER_WORDS[tok]
    return max(1, min(n, MAX_WHATIF_VEHICLES))


def reefer_for(question):
    """The virtual vehicle(s) a what-if should add: a refrigerated van by default, a 2-tonne truck when asked for a
    truck. `count` is how many of them (parsed from the question, default 1)."""
    q = question.lower()
    name = "reefer_2t" if re.search(r"\b(truck|lorry|2\s*t|2000|two[- ]tonne)\b", q) else "reefer_van"
    spec = next(v for v in VEHICLE_TYPES if v[0] == name)
    return {"type_name": spec[0], "capacity_kg": spec[1], "fixed_cost": spec[3], "per_km_cost": spec[4],
            "count": vehicle_count(question)}


# --------------------------------------------------------------------------------------------------- plan summary
def _reason_groups(ex):
    """Group the farmers who are NOT on a vehicle by the real reason the planner gave, so 15 farmers who were left out
    for one cause read as one card, not fifteen lines."""
    left = [e for e in ex["farmers"] if e["status"] != "hauled"]
    groups, order = {}, []
    for e in left:
        if e["status"] == "farmgate":
            key = ("farmgate", "")
            title, tone = "Sold at the farm gate: hauling would not beat the doorstep price", "info"
            detail = ("The planner only sends a truck when the farmer ends up with more than selling at the door. "
                      "These farmers lose nothing by staying home; their payout equals the doorstep value.")
            why = next((r["text"] for r in e["reasons"] if r["topic"] == "economics"), e["headline"])
        else:
            constraint = next((r["text"] for r in e["reasons"] if r["topic"] == "constraint"), "No vehicle could take this load.")
            key = ("unserved", constraint)
            title, tone = f"Got no truck: {constraint[:1].lower() + constraint[1:]}", "warn"
            detail = "Needs your decision. The plan does not invent a truck: add a suitable vehicle or contact the farmer."
            why = constraint
        if key not in groups:
            groups[key] = {"title": title, "tone": tone, "detail": detail, "farmers": []}
            order.append(key)
        groups[key]["farmers"].append({"id": e["farmer_id"], "crop": e["crop"], "qty_kg": round(e["qty_kg"], 1), "why": why})
    # operator decisions first
    return sorted((groups[k] for k in order), key=lambda g: g["tone"] != "warn")


def plan_summary(plan, plan_id):
    ex = explain.explain_plan(plan)
    s = ex["summary"]
    n, hauled, farmgate, unserved = s["farmers"], s["hauled"], s["farmgate"], s["unserved"]
    left = farmgate + unserved
    summ = _summary(plan)
    parts = [f"Plan {plan_id}: {hauled} of {n} farmers are on a vehicle."]
    if left == 0:
        parts.append("Every farmer has a vehicle, so nobody is unassigned.")
    else:
        parts.append(f"{_plural(left, 'farmer is', 'farmers are')} unassigned (not on any vehicle).")
        if farmgate:
            parts.append(f"{farmgate} sell at the farm gate because hauling would not pay them more than the doorstep price.")
        if unserved:
            parts.append(f"{unserved} wanted a truck but none could take the load, and need your decision.")
    sections = [{"kind": "metrics", "title": "The plan at a glance", "items": [
        {"label": "On a vehicle", "value": f"{hauled} of {n}"},
        {"label": "Sell at the farm gate", "value": str(farmgate), "hint": "hauling did not pay"},
        {"label": "Got no truck", "value": str(unserved), "hint": "needs the operator"},
        {"label": "Vehicles used", "value": fmt_value(summ.get("vehicles_used"), "n")},
        {"label": "Farmer value", "value": fmt_value(summ.get("net_return_incl_farmgate", summ.get("net_return")), "inr")},
        {"label": "Spoilage in transit", "value": fmt_value(summ.get("total_spoilage_kg"), "kg")},
    ]}]
    groups = _reason_groups(ex)
    if groups:
        sections.append({"kind": "reasons", "title": "Why these farmers are not on a vehicle", "groups": groups})
    if ex["refrigeration"]["need_refrigeration"]:
        sections.append({"kind": "note", "tone": "warn" if ex["refrigeration"]["on_non_refrigerated"] or ex["refrigeration"]["unserved"] else "info",
                         "text": ex["refrigeration"]["text"]})
    unassigned = [{"farmer_id": g_f["id"], "reason": g_f["why"]} for g in groups for g_f in g["farmers"]]
    tool = {"tool": "get_plan_summary", "plan_id": plan_id, "summary": summ, "assigned_count": hauled,
            "unassigned_count": left, "unassigned_farmers": unassigned, "farm_gate_count": farmgate, "no_truck_count": unserved}
    return {"answer": " ".join(parts), "sections": sections, "tool": tool}


# --------------------------------------------------------------------------------------------------- one farmer
def farmer_status(plan, plan_id, farmer_id):
    try:
        ex = explain.explain_plan(plan, farmer_id=farmer_id)
    except KeyError:
        return {"answer": f"Farmer {farmer_id} is not in plan {plan_id}. They may have left the plan or joined after it was computed.",
                "sections": [{"kind": "note", "tone": "warn", "text": "Compute a new plan if this farmer should be included."}],
                "tool": {"tool": "get_farmer_status", "plan_id": plan_id, "farmer": None, "allocation": None, "unassigned_reason": None}}
    e = ex["farmers"][0]
    where = {"hauled": "is on a vehicle", "farmgate": "is not on a vehicle: sells at the farm gate",
             "unserved": "is not on a vehicle: got no truck"}[e["status"]]
    key_topic = {"hauled": "vehicle", "farmgate": "economics", "unserved": "constraint"}[e["status"]]
    key_reason = next((r["text"] for r in e["reasons"] if r["topic"] == key_topic), e["headline"])
    answer = f"Farmer {farmer_id} ({e['crop']}, {e['qty_kg']:,.0f} kg) {where}. {key_reason}"
    pool = advisor._pool_for(_pools(plan), farmer_id)
    sections = [{"kind": "metrics", "title": f"Farmer {farmer_id}", "items": [
        {"label": "Outcome", "value": {"hauled": "Hauled", "farmgate": "Farm gate", "unserved": "No truck"}[e["status"]]},
        {"label": "Crop and quantity", "value": f"{e['crop']}, {e['qty_kg']:,.0f} kg"},
        {"label": "Expected payout", "value": fmt_value(e["payout_inr"], "inr")},
        {"label": "Refrigeration", "value": "Needed" if e["needs_refrigeration"] else "Not needed"},
    ]}, {"kind": "list", "title": "Why", "tone": "warn" if e["status"] == "unserved" else "info", "items": [r["text"] for r in e["reasons"]]}]
    allocation = ({"plan_id": plan_id, "vehicle_id": pool.get("vehicle_id"), "pool_id": pool.get("pool_id"),
                   "total_qty_kg": pool.get("total_qty_kg")} if e["status"] == "hauled" else None)
    tool = {"tool": "get_farmer_status", "plan_id": plan_id, "farmer": {"id": farmer_id, "crop": e["crop"], "qty_kg": e["qty_kg"]},
            "allocation": allocation, "status": e["status"],
            "unassigned_reason": None if allocation else next((r["text"] for r in e["reasons"]), None)}
    return {"answer": answer, "sections": sections, "tool": tool}


# --------------------------------------------------------------------------------------------------- comparing plans
def _metric_rows(a, b, keys=_COMPARE_KEYS):
    rows = []
    for k in keys:
        x, y = a.get(k), b.get(k)
        if not (_num(x) and _num(y)) or abs(x - y) < 1e-9:
            continue
        label, unit = label_for(k)
        d = y - x
        good = None if k in _NEUTRAL else ((d < 0) if k in _LOWER_IS_BETTER else (d > 0))
        rows.append({"key": k, "label": label, "before": fmt_value(x, unit), "after": fmt_value(y, unit),
                     "change": _signed(d, unit), "better": good, "raw": {"older": x, "newer": y, "change": round(d, 3)}})
    return rows


def _verdict(r):
    return "" if r["better"] is None else " (better)" if r["better"] else " (worse)"


def compare(old, new, old_id, new_id):
    rows = _metric_rows(_summary(old), _summary(new))
    ex = explain.explain_plan(new, old_plan=old)
    ch = ex["changes"]
    better = [r for r in rows if r["better"] is True]
    worse = [r for r in rows if r["better"] is False]
    parts = [f"Plan {new_id} against plan {old_id}: {ch['text']}"]
    if rows:
        top = rows[0]
        parts.append(f"{top['label']} moved from {top['before']} to {top['after']} ({top['change']}).")
    else:
        parts.append("The headline numbers are identical.")
    sections = []
    if rows:
        sections.append({"kind": "table", "title": "What changed in the numbers",
                         "columns": ["Measure", f"Plan {old_id}", f"Plan {new_id}", "Change"],
                         "rows": [[r["label"], r["before"], r["after"], r["change"] + _verdict(r)] for r in rows],
                         "note": f"{len(better)} better, {len(worse)} worse."})
    if ch["inputs"]:
        sections.append({"kind": "list", "title": "What changed in the inputs", "tone": "info", "items": [c["text"] for c in ch["inputs"]]})
    if ch["changed"]:
        sections.append({"kind": "table", "title": "Farmers whose outcome changed", "columns": ["Farmer", "What changed", "Cause"],
                         "rows": [[f"Farmer {c['farmer_id']}", "; ".join(c["why"]), c["cause"]] for c in ch["changed"][:15]],
                         "note": (f"Showing 15 of {len(ch['changed'])}." if len(ch["changed"]) > 15 else None)})
    tool = {"tool": "compare_plans", "plans": [{"plan_id": old_id, "summary": _summary(old)}, {"plan_id": new_id, "summary": _summary(new)}],
            "diff": {r["key"]: r["raw"] for r in rows}}
    return {"answer": " ".join(parts), "sections": sections, "tool": tool}


# --------------------------------------------------------------------------------------------------- payouts
def payouts(plan, plan_id, farmer_id=None):
    stm = advisor.payout_statements(plan)
    rows = stm["statements"]
    if farmer_id is not None:
        one = next((r for r in rows if r["farmer_id"] == farmer_id), None)
        if one is None:
            return {"answer": f"Farmer {farmer_id} is not in plan {plan_id}, so there is no payout estimate.", "sections": [],
                    "tool": {"tool": "get_payout_details", "plan_id": plan_id, "payouts": []}}
        low = (one.get("range_inr") or {}).get("low")
        risk = stm.get("risk_case") or {}
        items = [f"{l['label']}: {l['value']:,.2f}" if isinstance(l.get("value"), (int, float)) and "Rs" in l["label"]
                 else f"{l['label']}: {l['value']}" for l in one["lines"] if l.get("label") and l.get("value") is not None]
        answer = f"Farmer {farmer_id} can expect about {fmt_value(one['total_inr'], 'inr')}"
        if low is not None and low < one["total_inr"] - 0.5:
            answer += (f", or about {fmt_value(low, 'inr')} if mandi prices fall {risk.get('mandi_price_drop', 0.1) * 100:.0f}% "
                       f"and transport costs rise {risk.get('transport_cost_rise', 0.1) * 100:.0f}%")
        answer += "."
        return {"answer": answer, "sections": [{"kind": "list", "title": "How it is worked out", "tone": "info", "items": items}],
                "tool": {"tool": "get_payout_details", "plan_id": plan_id, "payouts": [one], "estimated_total": one["total_inr"]}}
    vals = [r["total_inr"] for r in rows]
    total = stm["total_inr"]
    avg = total / len(vals) if vals else 0
    ordered = sorted(rows, key=lambda r: -r["total_inr"])
    table_rows = []
    for r in ordered[:12]:
        low = (r.get("range_inr") or {}).get("low")
        table_rows.append([f"Farmer {r['farmer_id']}", {"hauled": "Hauled", "farmgate": "Farm gate", "unserved": "No truck"}.get(r["status"], r["status"]),
                           fmt_value(r["total_inr"], "inr"), fmt_value(low, "inr") if low is not None else "-"])
    answer = (f"Plan {plan_id} pays {len(rows)} farmers about {fmt_value(total, 'inr')} in total, "
              f"{fmt_value(avg, 'inr')} on average (lowest {fmt_value(min(vals), 'inr')}, highest {fmt_value(max(vals), 'inr')}). "
              "These are estimates: they rest on the assumed doorstep price.") if vals else "There are no payouts in this plan."
    sections = [{"kind": "metrics", "title": "Payout estimates", "items": [
        {"label": "Farmers", "value": str(len(rows))}, {"label": "Total", "value": fmt_value(total, "inr")},
        {"label": "Average", "value": fmt_value(avg, "inr")},
        {"label": "Operator fee", "value": fmt_value(stm.get("operator_fee_total_inr"), "inr"), "hint": f"{stm.get('operator_fee_pct', 0):g}% of the haul" if stm.get("operator_fee_pct") else None}]},
        {"kind": "table", "title": "Highest payouts" if len(ordered) > 12 else "Every farmer", "columns": ["Farmer", "Outcome", "Expected payout", "If prices fall and costs rise"],
         "rows": table_rows, "note": f"Showing 12 of {len(rows)}." if len(rows) > 12 else None}]
    tool = {"tool": "get_payout_details", "plan_id": plan_id, "payouts": rows, "estimated_total": total}
    return {"answer": answer, "sections": sections, "tool": tool}


# --------------------------------------------------------------------------------------------------- incidents
def incidents(items, plan_id):
    critical = [x for x in items if x.get("severity") == "critical"]
    if not items:
        answer = "There are no active cold-chain incidents. Every vehicle with a recent sensor reading is inside its crop limit."
        sections = [{"kind": "note", "tone": "info", "text": "Readings older than a few minutes are marked unreliable, never assumed safe."}]
    else:
        answer = (f"{_plural(len(items), 'active cold-chain incident')}" + (f", {len(critical)} of them critical" if critical else "") +
                  ". Open the Cold chain tab to approve, reject or escalate.")
        lines = []
        for x in items:
            d = x.get("details") or {}
            lines.append(f"Vehicle {x.get('vehicle_id')} ({str(x.get('severity', '')).capitalize()}): {d.get('explanation') or str(x.get('kind', '')).replace('_', ' ')}")
        sections = [{"kind": "list", "title": "Active incidents", "tone": "warn", "items": lines}]
    tool = {"tool": "get_sensor_incidents", "plan_id": plan_id, "incidents": items, "active_count": len(items), "critical_count": len(critical)}
    return {"answer": answer, "sections": sections, "tool": tool}


# --------------------------------------------------------------------------------------------------- what-if vehicle
def _vehicle_phrase(vehicle, count):
    kind = {"reefer_van": "refrigerated van", "reefer_2t": "refrigerated 2-tonne truck"}.get(
        vehicle["type_name"], vehicle["type_name"].replace("reefer_", "refrigerated ").replace("_", " "))
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}
    n = words.get(count, str(count))
    return f"{n} {kind}{'' if count == 1 else 's'} ({vehicle['capacity_kg']:,.0f} kg each)"


def scenario(base_plan, base_id, scen_plan, vehicle, virtual_id):
    """`scen_plan` has the same shape as a saved plan (its snapshot lists the virtual vehicle(s)). Nothing was saved.
    `virtual_id` is the id of the added vehicle, or a list of ids when several were added."""
    virtual_ids = [int(v) for v in (virtual_id if isinstance(virtual_id, (list, tuple, set)) else [virtual_id])]
    count = len(virtual_ids)
    b_sum, s_sum = _summary(base_plan), _summary(scen_plan)
    rows = _metric_rows(b_sum, s_sum)
    base_h, scen_h = hauled_ids(base_plan), hauled_ids(scen_plan)
    gained, lost = sorted(scen_h - base_h), sorted(base_h - scen_h)
    on_new = sorted(int(fid) for p in _pools(scen_plan) if p.get("vehicle_id") in virtual_ids for fid in p.get("farmer_ids") or [])
    used_new = len({p.get("vehicle_id") for p in _pools(scen_plan) if p.get("vehicle_id") in virtual_ids})
    name = _vehicle_phrase(vehicle, count)
    value_row = next((r for r in rows if r["key"] in ("net_return_incl_farmgate", "net_return")), None)
    its = "it" if count == 1 else "them"
    first = (f"If you add {name}, the optimizer would put {its} to work for {_plural(len(on_new), 'farmer')}"
             + ("." if count == 1 else f", using {used_new} of the {count} new vehicles.")
             if on_new else f"If you add {name}, the optimizer would not use {its}: the plan stays the same.")
    moves = []
    if gained:
        moves.append(f"{_plural(len(gained), 'more farmer')} would get a vehicle ({_ids(gained)})")
    if lost:
        moves.append(f"{_plural(len(lost), 'farmer')} would lose theirs ({_ids(lost)})")
    answer = first + (" " + "; ".join(moves)[:1].upper() + "; ".join(moves)[1:] + "." if moves else "")
    if value_row:
        answer += f" {value_row['label']} would change by {value_row['change']}."
    elif not on_new:
        answer += " No farmer would be better off."
    answer += " This is a simulation only: nothing was saved and your fleet is unchanged."
    sections = [{"kind": "note", "tone": "info", "text": "Simulation only. The saved plan, the fleet and every farmer record are untouched."}]
    if rows:
        sections.append({"kind": "table", "title": "Against the saved plan", "columns": ["Measure", "Saved plan", "With the extra vehicle", "Change"],
                         "rows": [[r["label"], r["before"], r["after"], r["change"] + _verdict(r)] for r in rows]})
    if gained:
        base_ex = {e["farmer_id"]: e for e in explain.explain_plan(base_plan)["farmers"]}
        items = []
        for fid in gained[:12]:
            was = base_ex.get(fid, {}).get("headline", "was not hauled")
            items.append(f"Farmer {fid}: {was[:1].lower() + was[1:]}; now on the new vehicle" if fid in on_new else f"Farmer {fid}: {was[:1].lower() + was[1:]}; now hauled")
        sections.append({"kind": "list", "title": "Farmers who would now get a vehicle", "tone": "info", "items": items})
    elif not on_new and (_summary(base_plan).get("total_unserved_no_vehicle_kg") or 0) <= 0:
        sections.append({"kind": "note", "tone": "info", "text": "Nobody is waiting for a truck in the saved plan, so an extra vehicle has nobody to carry."})
    tool = {"tool": "simulate_reefer_vehicle", "baseline_plan_id": base_id, "virtual_vehicle": f"{vehicle['type_name']} ({vehicle['capacity_kg']:,.0f} kg)", "vehicles_added": count,
            "new_vehicles_used": used_new,
            "baseline_summary": b_sum, "scenario_summary": s_sum,
            "metric_diff": {r["key"]: {"baseline": r["raw"]["older"], "scenario": r["raw"]["newer"], "change": r["raw"]["change"]} for r in rows},
            "farmers_gaining_a_vehicle": gained, "simulation_saved": False}
    return {"answer": answer, "sections": sections, "tool": tool}


def no_plan(tool):
    return {"answer": "No logistics plan has been computed yet. Compute a plan on the Plan tab, then ask again.",
            "sections": [{"kind": "note", "tone": "warn", "text": "The copilot reads the saved plan; it cannot answer before one exists."}],
            "tool": {"tool": tool, "summary": {}, "unassigned_farmers": []}}
