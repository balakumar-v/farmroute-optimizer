"""
coldchain.py -- is the produce on each vehicle staying cold enough, and what did the operator decide when it was not.

What it is: a RULE ENGINE on limits the FPO can edit, not a trained prediction model. For every vehicle that carries
produce in the PUBLISHED plan it reads that vehicle's own sensor and decides one of
    ok          reporting, at or under the limit
    excursion   the latest reading is over the limit of the most sensitive crop on board
    stale       it reported before but has not for STALE_S seconds: the temperature is UNKNOWN, never assumed safe
    sensor_fault the latest value is outside what the sensor can measure (-40..80 C)
    no_data     it has not reported in the last LOOKBACK_S: not instrumented, or the trip is long over (no incident)
A vehicle's sensor posts to POST /sensors/reading with pool_id "<plan_id>:<vehicle_id>" (hardware/README.md).
Hired-on-the-spot trucks have no id the plan could name, so they cannot be watched; the scan reports how many.

Incidents (excursion, stale_sensor, sensor_fault) are stored, deduplicated per plan + vehicle + kind, with the affected
farmers, the accumulated exposure (degree-hours over the limit) and recommended actions. NOTHING is applied
automatically: the operator approves, rejects (with a reason) or escalates, and every step is kept in an append-only
history. Scanning happens when a vehicle's reading arrives, when the dashboard loads, and on POST /coldchain/scan; a
silent sensor only shows up when one of those runs, so schedule a scan (every minute is plenty) if no one watches.
"""
import json
import math
import time
from typing import Optional

from fastapi import HTTPException

# Starting limits (deg C) from general post-harvest handling guidance, rounded for the crops this app plans. They are
# NOT a validated standard for your produce or route: the FPO edits them (PUT /coldchain/limits). Unknown crops use
# FALLBACK_LIMIT_C.
DEFAULT_LIMITS_C = {"tomato": 13.0, "onion": 30.0, "potato": 25.0, "cauliflower": 8.0, "mango": 13.0, "spinach": 6.0}
FALLBACK_LIMIT_C = 25.0
LIMIT_RANGE_C = (-5.0, 50.0)

STALE_S = 300.0                 # no reading for this long: the temperature is unknown (same as the room sensor's FRESH_S)
LOOKBACK_S = 6 * 3600.0         # readings older than this are not looked at
CRITICAL_OVER_C = 3.0           # this far over the limit, or ...
CRITICAL_DEGREE_HOURS = 1.0     # ... this much accumulated exposure, makes an excursion critical
SENSOR_MIN_C, SENSOR_MAX_C = -40.0, 80.0     # the DHT22's range; anything else is a fault, not a temperature
RENOTIFY_S = 1800.0             # after a decision, the same problem on the same vehicle is not raised again for this long
SERIES_POINTS = 30

KIND_OF = {"excursion": "excursion", "stale": "stale_sensor", "sensor_fault": "sensor_fault"}
ACTIVE = ("open", "escalated")
DECISIONS = {"approve": "approved", "reject": "rejected", "escalate": "escalated"}
REJECT_REASONS = ("false_alarm", "trip_finished", "sensor_replaced", "other")


# ---------------------------------------------------------------- limits
def load_limits(conn) -> dict:
    """crop -> {max_c, default_c, custom} for every crop the app plans (plus any crop with a stored limit)."""
    from logistics_lib_v2 import CROPS
    stored = {r["crop"]: float(r["max_c"]) for r in conn.execute("SELECT crop, max_c FROM cold_chain_limits").fetchall()}
    out = {}
    for crop in sorted(set(CROPS) | set(stored)):
        d = DEFAULT_LIMITS_C.get(crop, FALLBACK_LIMIT_C)
        out[crop] = {"max_c": stored.get(crop, d), "default_c": d, "custom": crop in stored}
    return out


def set_limit(conn, crop: str, max_c: float) -> None:
    from logistics_lib_v2 import CROPS
    if crop not in CROPS:
        raise HTTPException(404, f"Unknown crop '{crop}'. Known crops: {sorted(CROPS)}")
    if not math.isfinite(max_c) or not LIMIT_RANGE_C[0] <= max_c <= LIMIT_RANGE_C[1]:
        raise HTTPException(422, f"The limit must be between {LIMIT_RANGE_C[0]:g} and {LIMIT_RANGE_C[1]:g} C.")
    conn.execute("INSERT INTO cold_chain_limits (crop, max_c, updated_at) VALUES (%s, %s, %s) "
                 "ON CONFLICT (crop) DO UPDATE SET max_c = EXCLUDED.max_c, updated_at = EXCLUDED.updated_at",
                 (crop, max_c, time.time()))


def reset_limit(conn, crop: str) -> None:
    conn.execute("DELETE FROM cold_chain_limits WHERE crop = %s", (crop,))


# ---------------------------------------------------------------- what is on each vehicle (pure)
def vehicle_loads(plan: dict):
    """-> (loads, idle_refrigerated_ids, hired_trips). loads[vehicle_id] lists the farmers whose produce rides it."""
    from logistics_lib_v2 import CROPS
    snap, pools = plan["input_snapshot"], plan["integrated_logistics_optimization"]["pools"]
    farmers, fleet = {f["id"]: f for f in snap["farmers"]}, {v["id"]: v for v in snap["fleet"]}
    loads, hired = {}, 0
    for p in pools:
        if p.get("sold_at_farmgate") or p.get("withheld") or p.get("vehicle_id") is None:
            continue
        if p.get("spot_hire") or p["vehicle_id"] not in fleet:
            hired += 1
            continue
        v = fleet[p["vehicle_id"]]
        load = loads.setdefault(v["id"], {"vehicle_id": v["id"], "type": v["type_name"], "refrigerated": bool(v["refrigerated"]),
                                          "capacity_kg": float(v["capacity_kg"]), "farmers": [], "markets": []})
        for fid in p["farmer_ids"]:
            load["farmers"].append({"farmer_id": fid, "crop": farmers[fid]["crop"], "qty_kg": round(float(farmers[fid]["qty_kg"]), 1)})
        load["markets"] = sorted(set(load["markets"]) | set(p["markets_used"]))
    for load in loads.values():
        load["crops"] = sorted({f["crop"] for f in load["farmers"]})
        load["kg"] = round(sum(f["qty_kg"] for f in load["farmers"]), 1)
        load["needs_refrigeration"] = any(CROPS.get(c, {}).get("needs_refrigeration") for c in load["crops"])
    idle = sorted(v["id"] for v in fleet.values() if v["refrigerated"] and v["id"] not in loads)
    return loads, idle, hired


def limit_for(load: dict, limits: dict):
    """The vehicle's limit is the strictest of the crops on board. -> (limit_c, the crop that sets it)."""
    crop = min(load["crops"], key=lambda c: limits.get(c, {"max_c": FALLBACK_LIMIT_C})["max_c"])
    return limits.get(crop, {"max_c": FALLBACK_LIMIT_C})["max_c"], crop


# ---------------------------------------------------------------- reading one vehicle's sensor (pure)
def analyse_readings(rows: list, limit_c: float, now: float) -> dict:
    """`rows`: [{received_at, temperature}] oldest first, within the lookback. See the module docstring for `status`.
    Exposure is degree-hours above the limit, summed between consecutive readings; a gap longer than STALE_S is
    counted as unobserved time, never as safe time and never as exposure."""
    if not rows:
        return {"status": "no_data", "latest": None, "n_readings": 0}
    valid = [r for r in rows if r["temperature"] is not None and math.isfinite(r["temperature"])
             and SENSOR_MIN_C <= r["temperature"] <= SENSOR_MAX_C]
    last = rows[-1]
    latest = {"temp_c": None if last["temperature"] is None else round(float(last["temperature"]), 1),
              "received_at": last["received_at"], "age_s": max(0.0, now - last["received_at"])}
    out = {"latest": latest, "n_readings": len(rows), "invalid_readings": len(rows) - len(valid), "limit_c": limit_c,
           "series": [{"t": r["received_at"], "temp_c": round(float(r["temperature"]), 1)} for r in valid[-SERIES_POINTS:]]}
    exposure_s_c = above_s = unobserved_s = 0.0
    for a, b in zip(valid, valid[1:]):
        dt = b["received_at"] - a["received_at"]
        if dt <= 0:
            continue
        if dt > STALE_S:
            unobserved_s += dt
            continue
        ea, eb = max(0.0, a["temperature"] - limit_c), max(0.0, b["temperature"] - limit_c)
        exposure_s_c += dt * (ea + eb) / 2
        if ea > 0 or eb > 0:
            above_s += dt
    if valid and last in valid:                    # the reading still holds until it goes stale
        tail = min(max(0.0, now - last["received_at"]), STALE_S)
        exposure_s_c += tail * max(0.0, last["temperature"] - limit_c)
        if last["temperature"] > limit_c:
            above_s += tail
    out.update({"peak_c": round(max((r["temperature"] for r in valid), default=0.0), 1),
                "degree_hours": round(exposure_s_c / 3600.0, 2), "minutes_above_limit": round(above_s / 60.0, 1),
                "unobserved_minutes": round(unobserved_s / 60.0, 1)})
    if last not in valid:
        out["status"] = "sensor_fault"
    elif latest["age_s"] > STALE_S:
        out["status"] = "stale"
    elif last["temperature"] > limit_c:
        out["status"] = "excursion"
    else:
        out["status"] = "ok"
    return out


def severity_of(a: dict, load: dict) -> str:
    if a["status"] == "excursion":
        over = a["latest"]["temp_c"] - a["limit_c"]
        return "critical" if over >= CRITICAL_OVER_C or a["degree_hours"] >= CRITICAL_DEGREE_HOURS else "warning"
    last_hot = a["latest"]["temp_c"] is not None and a["latest"]["temp_c"] > a["limit_c"]
    return "critical" if load["needs_refrigeration"] or last_hot else "warning"


# ---------------------------------------------------------------- what to do, and why (pure, from the facts only)
def _farmer_list(load: dict) -> str:
    ids = sorted({f["farmer_id"] for f in load["farmers"]})
    return ", ".join(map(str, ids[:8])) + (f" and {len(ids) - 8} more" if len(ids) > 8 else "")


def recommend(a: dict, load: dict, idle_reefers: list, severity: str) -> list:
    r = []
    if a["status"] == "excursion":
        r.append({"id": "inspect_unit", "text": ("Check the refrigeration unit, its power and the door seals." if load["refrigerated"] else
                                                  "This vehicle has no refrigeration: shade the load and shorten the time on the road.")})
        r.append({"id": "deliver_first", "text": f"Deliver this vehicle's load first: farmers {_farmer_list(load)} ({load['kg']:,.0f} kg)."})
        if idle_reefers and (not load["refrigerated"] or severity == "critical"):
            ids = ", ".join(map(str, idle_reefers[:5]))
            r.append({"id": "move_to_reefer", "text": f"Refrigerated vehicle{'s' if len(idle_reefers) > 1 else ''} {ids} {'are' if len(idle_reefers) > 1 else 'is'} not on a trip in this plan: consider moving the load."})
        r.append({"id": "inspect_produce", "text": "Check the condition of the produce before it is sold."})
    elif a["status"] == "stale":
        r.append({"id": "manual_check", "text": "The temperature is unknown. Do not assume it is safe: ask the driver for a manual temperature reading now."})
        r.append({"id": "inspect_sensor", "text": "Check the sensor's power and Wi-Fi, and that it is the right device for this vehicle."})
        if load["needs_refrigeration"]:
            r.append({"id": "deliver_first", "text": f"This load needs cold storage: deliver it first (farmers {_farmer_list(load)}, {load['kg']:,.0f} kg)."})
    else:
        r.append({"id": "inspect_sensor", "text": "Replace or re-seat the sensor: its latest value is not a possible temperature."})
        r.append({"id": "manual_check", "text": "Take a manual temperature reading until the sensor is fixed."})
    return r


def explain(a: dict, load: dict, limit_crop: str) -> str:
    """Plain words from the numbers above. Never invents a cause: it says what was read and what is unknown."""
    what = f"Vehicle {load['vehicle_id']} ({'refrigerated ' if load['refrigerated'] else 'non-refrigerated '}{load['type']}) carries " \
           f"{load['kg']:,.0f} kg of {', '.join(load['crops'])} for {len({f['farmer_id'] for f in load['farmers']})} farmer(s)."
    lim = f"The limit is {a['limit_c']:g} C, set by {limit_crop}, the most sensitive crop on board."
    t = a["latest"]
    if a["status"] == "excursion":
        above = "under a minute" if a["minutes_above_limit"] < 1 else f"{a['minutes_above_limit']:g} minutes"
        dh = "so little that it is negligible so far" if a["degree_hours"] < 0.01 else f"{a['degree_hours']:g} degree-hours over the limit"
        return (f"{what} {lim} Its sensor reads {t['temp_c']:g} C, {t['temp_c'] - a['limit_c']:.1f} C over. In the last readings it was above the limit for "
                f"{above} (peak {a['peak_c']:g} C), a total exposure of {dh}."
                + (f" {a['unobserved_minutes']:g} minutes had no readings and are not counted." if a["unobserved_minutes"] else ""))
    if a["status"] == "stale":
        last = "" if t["temp_c"] is None else f" The last value was {t['temp_c']:g} C" + (", over the limit" if t["temp_c"] > a["limit_c"] else ", within the limit") + "."
        return (f"{what} {lim} Its sensor has not reported for {t['age_s'] / 60:.0f} minutes, so the temperature is unknown and is not being assumed safe.{last}")
    return (f"{what} Its sensor sent a value that is not a possible temperature (the last was {t['temp_c']}). "
            f"{a['invalid_readings']} of the last {a['n_readings']} readings were like this.")


# ---------------------------------------------------------------- scanning
_LOADS_CACHE = {}


def _loads_for(plan_id: int, get_plan):
    if plan_id not in _LOADS_CACHE:                    # a computed plan never changes, so this is safe to keep
        if len(_LOADS_CACHE) > 8:
            _LOADS_CACHE.clear()
        _LOADS_CACHE[plan_id] = vehicle_loads(get_plan(plan_id))
    return _LOADS_CACHE[plan_id]


def _event(conn, incident_id, actor, action, note=None, now=None):
    conn.execute("INSERT INTO cold_chain_incident_events (incident_id, at, actor, action, note) VALUES (%s, %s, %s, %s, %s)",
                 (incident_id, time.time() if now is None else now, actor, action, note))


def _details(a, load, limit_crop, idle, severity):
    return {"sensor_id": f"{load['_plan_id']}:{load['vehicle_id']}", "status": a["status"], "limit_c": a["limit_c"], "limit_crop": limit_crop,
            "latest": a["latest"], "peak_c": a.get("peak_c"), "minutes_above_limit": a.get("minutes_above_limit"),
            "degree_hours": a.get("degree_hours"), "unobserved_minutes": a.get("unobserved_minutes"), "series": a.get("series", []),
            "vehicle": {"id": load["vehicle_id"], "type": load["type"], "refrigerated": load["refrigerated"], "capacity_kg": load["capacity_kg"]},
            "load": {"kg": load["kg"], "crops": load["crops"], "farmers": load["farmers"], "markets": load["markets"]},
            "idle_refrigerated": idle, "recommendations": recommend(a, load, idle, severity), "explanation": explain(a, load, limit_crop)}


def _upsert(conn, plan_id, vid, kind, severity, details, farmer_ids, now):
    row = conn.execute("SELECT id, severity, details FROM cold_chain_incidents WHERE plan_id = %s AND vehicle_id = %s AND kind = %s "
                       "AND status = ANY(%s) ORDER BY id DESC LIMIT 1", (plan_id, vid, kind, list(ACTIVE))).fetchone()
    if row:
        keep = json.loads(row["details"])
        for k in ("ai_summary",):                       # what the operator asked for stays through refreshes
            if k in keep:
                details[k] = keep[k]
        worse = severity == "critical" and row["severity"] != "critical"
        conn.execute("UPDATE cold_chain_incidents SET severity = %s, last_seen_at = %s, details = %s WHERE id = %s",
                     ("critical" if worse else row["severity"], now, json.dumps(details), row["id"]))
        if worse:
            _event(conn, row["id"], "system", "worsened", f"now {severity}", now)
        return row["id"], False
    recent = conn.execute("SELECT 1 FROM cold_chain_incidents WHERE plan_id = %s AND vehicle_id = %s AND kind = %s AND decided_at > %s "
                          "AND status IN ('approved', 'rejected') LIMIT 1", (plan_id, vid, kind, now - RENOTIFY_S)).fetchone()
    if recent:
        return None, False
    iid = conn.execute("INSERT INTO cold_chain_incidents (plan_id, vehicle_id, kind, severity, status, opened_at, last_seen_at, farmer_ids, details) "
                       "VALUES (%s, %s, %s, %s, 'open', %s, %s, %s, %s) RETURNING id",
                       (plan_id, vid, kind, severity, now, now, json.dumps(farmer_ids), json.dumps(details))).fetchone()["id"]
    _event(conn, iid, "system", "detected", details["explanation"], now)
    return iid, True


def scan(conn, plan_id: int, get_plan, now: Optional[float] = None, only_vehicle: Optional[int] = None) -> dict:
    """Read every watched vehicle's sensor for the plan and open, refresh or close incidents. Returns each vehicle's
    status. Safe to call often: it only writes when something is wrong or changed."""
    now = time.time() if now is None else now
    loads, idle, hired = _loads_for(plan_id, get_plan)
    limits = load_limits(conn)
    vids = [only_vehicle] if only_vehicle is not None else sorted(loads)
    rows = conn.execute("SELECT pool_id, temperature, received_at FROM sensor_readings WHERE pool_id = ANY(%s) AND received_at > %s "
                        "ORDER BY pool_id, received_at", ([f"{plan_id}:{v}" for v in vids], now - LOOKBACK_S)).fetchall()
    by_pool = {}
    for r in rows:
        by_pool.setdefault(r["pool_id"], []).append({"temperature": r["temperature"], "received_at": r["received_at"]})
    vehicles, opened = [], []
    for vid in vids:
        if vid not in loads:
            continue
        load = {**loads[vid], "_plan_id": plan_id}
        limit_c, limit_crop = limit_for(load, limits)
        a = analyse_readings(by_pool.get(f"{plan_id}:{vid}", []), limit_c, now)
        a.setdefault("limit_c", limit_c)
        item = {"vehicle_id": vid, "type": load["type"], "refrigerated": load["refrigerated"], "kg": load["kg"], "crops": load["crops"],
                "farmers": len({f["farmer_id"] for f in load["farmers"]}), "limit_c": limit_c, "limit_crop": limit_crop,
                "status": a["status"], "latest": a.get("latest"), "degree_hours": a.get("degree_hours"),
                "minutes_above_limit": a.get("minutes_above_limit"), "incident_id": None}
        kind = KIND_OF.get(a["status"])
        if kind:
            sev = severity_of(a, load)
            iid, new = _upsert(conn, plan_id, vid, kind, sev, _details(a, load, limit_crop, idle, sev),
                               sorted({f["farmer_id"] for f in load["farmers"]}), now)
            item["incident_id"] = iid
            if new:
                opened.append(iid)
        if a["status"] == "ok":                        # an excursion stays open for a person to decide, but note that it has eased
            for r in conn.execute("SELECT id, details FROM cold_chain_incidents WHERE plan_id = %s AND vehicle_id = %s AND kind = 'excursion' "
                                  "AND status = ANY(%s)", (plan_id, vid, list(ACTIVE))).fetchall():
                d = json.loads(r["details"])
                if "back_in_limit" not in d:
                    d["back_in_limit"] = {"at": now, "temp_c": a["latest"]["temp_c"]}
                    conn.execute("UPDATE cold_chain_incidents SET details = %s WHERE id = %s", (json.dumps(d), r["id"]))
                    _event(conn, r["id"], "system", "back_in_limit", f"Reading is {a['latest']['temp_c']:g} C, within the limit again. Still needs your decision.", now)
        # a silent sensor that speaks again, or a fault that clears, closes itself: the thing being watched is gone
        for old_kind, still in (("stale_sensor", a["status"] == "stale"), ("sensor_fault", a["status"] == "sensor_fault")):
            if not still and a["status"] in ("ok", "excursion", "sensor_fault", "stale"):
                for r in conn.execute("SELECT id FROM cold_chain_incidents WHERE plan_id = %s AND vehicle_id = %s AND kind = %s AND status = ANY(%s)",
                                      (plan_id, vid, old_kind, list(ACTIVE))).fetchall():
                    conn.execute("UPDATE cold_chain_incidents SET status = 'resolved', decided_at = %s, decided_by = 'system' WHERE id = %s", (now, r["id"]))
                    _event(conn, r["id"], "system", "auto_resolved", "The sensor is reporting normally again.", now)
        vehicles.append(item)
    return {"plan_id": plan_id, "now": now, "vehicles": vehicles, "opened": opened, "hired_trips_unwatched": hired,
            "watched": len(loads), "idle_refrigerated": idle}


# ---------------------------------------------------------------- incidents: reading and deciding
def _view(r, events=None):
    out = {"id": r["id"], "plan_id": r["plan_id"], "vehicle_id": r["vehicle_id"], "kind": r["kind"], "severity": r["severity"],
           "status": r["status"], "opened_at": r["opened_at"], "last_seen_at": r["last_seen_at"], "farmer_ids": json.loads(r["farmer_ids"]),
           "decided_by": r["decided_by"], "decided_at": r["decided_at"], "decision_note": r["decision_note"], "reason_code": r["reason_code"],
           "details": json.loads(r["details"])}
    if events is not None:
        out["events"] = events
    return out


def list_incidents(conn, status: str = "active", plan_id: Optional[int] = None) -> list:
    if status not in ("active", "open", "escalated", "approved", "rejected", "resolved", "all"):
        raise HTTPException(400, "status must be active, open, escalated, approved, rejected, resolved or all")
    want = list(ACTIVE) if status == "active" else None if status == "all" else [status]
    rows = conn.execute("SELECT * FROM cold_chain_incidents WHERE (%s::text[] IS NULL OR status = ANY(%s)) AND (%s::int IS NULL OR plan_id = %s) "
                        "ORDER BY (severity = 'critical') DESC, opened_at DESC", (want, want, plan_id, plan_id)).fetchall()
    return [_view(r) for r in rows]


def get_incident(conn, incident_id: int) -> dict:
    r = conn.execute("SELECT * FROM cold_chain_incidents WHERE id = %s", (incident_id,)).fetchone()
    if r is None:
        raise HTTPException(404, f"No incident {incident_id}.")
    ev = conn.execute("SELECT at, actor, action, note FROM cold_chain_incident_events WHERE incident_id = %s ORDER BY id", (incident_id,)).fetchall()
    return _view(r, [dict(e) for e in ev])


def decide(conn, incident_id: int, decision: str, operator: str, note: str = "", reason_code: Optional[str] = None,
           accepted: Optional[list] = None, now: Optional[float] = None) -> dict:
    """approve (accept the recommendations, or just the ones named), reject (needs a reason) or escalate (needs a note).
    Nothing is applied to any plan or vehicle: this is the record that a person looked and chose."""
    now = time.time() if now is None else now
    if decision not in DECISIONS:
        raise HTTPException(422, f"decision must be one of {list(DECISIONS)}")
    operator, note = operator.strip(), note.strip()
    if not operator:
        raise HTTPException(422, "Say who is deciding.")
    if decision == "reject" and reason_code not in REJECT_REASONS:
        raise HTTPException(422, f"A rejection needs a reason: one of {list(REJECT_REASONS)}")
    if decision == "escalate" and not note:
        raise HTTPException(422, "An escalation needs a note saying to whom and why.")
    row = conn.execute("SELECT * FROM cold_chain_incidents WHERE id = %s FOR UPDATE", (incident_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No incident {incident_id}.")
    allowed = {"open": ("approve", "reject", "escalate"), "escalated": ("approve", "reject")}.get(row["status"], ())
    if decision not in allowed:
        raise HTTPException(409, f"This incident is {row['status']}; it cannot be {DECISIONS[decision]}.")
    details = json.loads(row["details"])
    if decision == "approve":
        known = {x["id"] for x in details["recommendations"]}
        accepted = sorted(known) if accepted is None else accepted
        if not set(accepted) <= known:
            raise HTTPException(422, f"Unknown action(s) {sorted(set(accepted) - known)}; this incident offers {sorted(known)}")
        details["accepted_actions"] = accepted
        note = note or f"Accepted: {', '.join(accepted) or 'nothing'}"
    conn.execute("UPDATE cold_chain_incidents SET status = %s, decided_by = %s, decided_at = %s, decision_note = %s, reason_code = %s, details = %s "
                 "WHERE id = %s", (DECISIONS[decision], operator, now, note, reason_code, json.dumps(details), incident_id))
    _event(conn, incident_id, operator, decision, note + (f" [{reason_code}]" if reason_code else ""), now)
    return get_incident(conn, incident_id)


def attach_ai_summary(conn, incident_id: int, text: str, operator: str) -> dict:
    row = conn.execute("SELECT details FROM cold_chain_incidents WHERE id = %s FOR UPDATE", (incident_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"No incident {incident_id}.")
    details = json.loads(row["details"])
    details["ai_summary"] = text
    conn.execute("UPDATE cold_chain_incidents SET details = %s WHERE id = %s", (json.dumps(details), incident_id))
    _event(conn, incident_id, operator.strip() or "operator", "ai_summary", "An AI-written summary was added (facts are unchanged).")
    return get_incident(conn, incident_id)


def summary_facts(inc: dict) -> dict:
    """What an AI summary may see: the numbers and the recommendations. No farmer ids, names or phone numbers."""
    d = inc["details"]
    return {"problem": inc["kind"], "severity": inc["severity"], "vehicle_refrigerated": d["vehicle"]["refrigerated"],
            "crops": d["load"]["crops"], "load_kg": round(d["load"]["kg"]), "farmers_affected": len(inc["farmer_ids"]),
            "limit_c": d["limit_c"], "limit_set_by": d["limit_crop"], "latest_temp_c": d["latest"]["temp_c"],
            "minutes_since_last_reading": round(d["latest"]["age_s"] / 60), "peak_c": d["peak_c"], "minutes_above_limit": d["minutes_above_limit"],
            "degree_hours_over_limit": d["degree_hours"], "recommended_actions": [r["text"] for r in d["recommendations"]]}


# ---------------------------------------------------------------- what the farmer sees
def farmer_alert(conn, farmer_id: int, plan_id: Optional[int]) -> Optional[dict]:
    """A calm status for a farmer whose produce is on a vehicle with a live or just-handled incident, else None."""
    if plan_id is None:
        return None
    for r in conn.execute("SELECT status, farmer_ids FROM cold_chain_incidents WHERE plan_id = %s AND status IN ('open', 'escalated', 'approved') "
                          "ORDER BY id DESC", (plan_id,)).fetchall():
        if farmer_id in json.loads(r["farmer_ids"]):
            return {"state": "handled" if r["status"] == "approved" else "checking"}
    return None
