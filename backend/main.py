"""
main.py
-------
FastAPI app for the FPO decision-layer course demo backend.

Endpoints:
    POST /farmers            GET /farmers
    POST /vehicles           GET /vehicles
    POST /markets             GET /markets
    POST /plan/compute
    GET  /plan/{plan_id}
    GET  /plan/{plan_id}/fleet-advice | impact | payout | fairness | fleet-usage | payout/{farmer_id}
         | driver-sheet/{vehicle_id} | diff/{old_plan_id}        POST /plan/{plan_id}/quote-check
    POST /farmers/upload     (csv/xlsx bulk add)
    POST /sensors/reading
    POST /reset
    /farmer/push[/key|/subscribe|/unsubscribe]  (farmer: phone notifications, see push.py)
    /api/whatsapp/health | webhook (GET verify, POST delivery events) | statuses | send-otp | notify/*  (Meta WhatsApp Cloud API, see whatsapp_service.py)
    GET  /health             (public, no token: liveness + database check; 503 if the database is down)
    GET/DELETE /farmers/phones   DELETE /farmers/{id}/phone   (admin: phone numbers)
    /farmer/phone[/start|/verify]  (farmer: register a number by code)
    POST /farmer/chat   POST /farmer/requests/{id}/confirm|withdraw   GET /farmer/requests   (farmer: change requests)
    GET /change-requests   POST /change-requests/preview|approve   POST /change-requests/{id}/reject
    GET/PUT /change-window                                           (admin: decide change requests)

See README.md for example request/response JSON.
"""

import copy
import dataclasses
import datetime
import json
import logging
import os
import re
import time
from typing import Optional, List

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from database import get_conn, init_db
from logistics_lib_v2 import (
    Farmer as LibFarmer,
    Vehicle as LibVehicle,
    Market as LibMarket,
    CROPS,
    VEHICLE_TYPES,
    fresh_capacity,
)
from schemas import (
    ConsentIn, IncidentDecisionIn, IncidentSummaryIn, LimitIn, LoginIn, PhoneStartIn, PhoneVerifyIn, PushSubscribeIn, PushUnsubscribeIn, QuoteCheckIn,
    WhatsAppOtpIn, PlanActivationIn, SubscriptionRenewalIn, PaymentConfirmationIn,
    FarmerIn, FarmerOut,
    VehicleIn, VehicleOut,
    MarketIn, MarketOut,
    SensorReadingIn, SensorReadingOut,
)
import advisor
import auth
import change_requests
import chat_llm
import coldchain
import consent
import explain
import farmer_upload
import notify
import phones
import push
import whatsapp_service
import roads
from change_requests import ApproveIn, AssistConfirmIn, AssistIn, ChangeError, ChatIn, IdsIn, RejectIn, WindowIn
from visualization_adapter import ALGO_KEYS, build_plan_visualization

VEHICLE_TYPES_BY_NAME = {t[0]: t for t in VEHICLE_TYPES}

app = FastAPI(title="FPO Decision Layer API", version="0.1.0",
              dependencies=[Depends(auth.admin_guard)])   # default-deny: see auth.py

# The frontend is a static index.html/app.js pair opened either straight
# from disk (file://) or via a local dev server on some other port than
# the API's :8000 -- both are cross-origin from the browser's point of
# view, so without this the frontend's fetch() calls fail silently with
# a CORS error before they ever reach a route below. Local course demo,
# no auth -- wide open is fine here.
# ALLOWED_ORIGINS: comma-separated frontend origins (no trailing slash), e.g.
# "https://my-app.onrender.com". Unset = "*" (any site), fine for local dev.
_allowed_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    init_db()


# =========================================================================
# health
# =========================================================================

@app.get("/health")
def health():
    """Public liveness/readiness probe (exempt from the admin token, see auth.PUBLIC_PATHS).
    200 {"status": "ok"} when the database answers SELECT 1, else 503 {"status": "degraded"}.
    Never echoes the error text: it can contain the connection string."""
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
        db = "ok"
    except Exception:
        db = "unavailable"
    body = {"status": "ok" if db == "ok" else "degraded", "database": db, "version": app.version,
            "time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    return JSONResponse(body, status_code=200 if db == "ok" else 503)


# =========================================================================
# farmers
# =========================================================================

@app.post("/farmers", response_model=FarmerOut)
def create_farmer(farmer: FarmerIn):
    needs_refrig = farmer.needs_refrigeration
    if needs_refrig is None:
        needs_refrig = CROPS[farmer.crop]["needs_refrigeration"]

    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO farmers (lat, lng, crop, qty_kg, ready_hr, deadline_hr, needs_refrigeration) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (farmer.lat, farmer.lng, farmer.crop, farmer.qty_kg,
             farmer.ready_hr, farmer.deadline_hr, int(needs_refrig)),
        )
        conn.commit()
        fid = cur.fetchone()["id"]

    return FarmerOut(
        id=fid, lat=farmer.lat, lng=farmer.lng, crop=farmer.crop,
        qty_kg=farmer.qty_kg, ready_hr=farmer.ready_hr, deadline_hr=farmer.deadline_hr,
        needs_refrigeration=needs_refrig,
    )


@app.post("/farmers/upload")
async def upload_farmers(file: UploadFile = File(...), dry_run: bool = False):
    """Bulk-add farmers from a .csv or .xlsx (columns: lat, lng, crop, qty_kg, ready_hr, deadline_hr, and optional
    needs_refrigeration). All-or-nothing: any invalid row returns 422 with every error and stores nothing.
    dry_run=true validates without storing."""
    data = await file.read(farmer_upload.MAX_BYTES + 1)
    farmers, errors = farmer_upload.parse_farmers(file.filename or "", data)
    if errors:
        raise HTTPException(422, {"message": f"{len(errors)} problem(s) found; nothing was added.", "errors": errors})
    if not dry_run:
        with get_conn() as conn:
            for f in farmers:
                refrig = f.needs_refrigeration if f.needs_refrigeration is not None \
                    else CROPS[f.crop]["needs_refrigeration"]
                conn.execute(
                    "INSERT INTO farmers (lat, lng, crop, qty_kg, ready_hr, deadline_hr, needs_refrigeration) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (f.lat, f.lng, f.crop, f.qty_kg, f.ready_hr, f.deadline_hr, int(refrig)))
            conn.commit()
    return {"farmers": len(farmers), "stored": not dry_run}


@app.get("/farmers", response_model=List[FarmerOut])
def list_farmers():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM farmers ORDER BY id").fetchall()
    return [
        FarmerOut(
            id=r["id"], lat=r["lat"], lng=r["lng"], crop=r["crop"], qty_kg=r["qty_kg"],
            ready_hr=r["ready_hr"], deadline_hr=r["deadline_hr"],
            needs_refrigeration=bool(r["needs_refrigeration"]), active=bool(r["active"]),
        )
        for r in rows
    ]


# =========================================================================
# vehicles
# =========================================================================

@app.post("/vehicles", response_model=List[VehicleOut])
def create_vehicles(vehicle: VehicleIn):
    _, cap, refrig, fixed_cost, per_km_cost = VEHICLE_TYPES_BY_NAME[vehicle.type_name]

    created_ids = []
    with get_conn() as conn:
        for _ in range(vehicle.count):
            cur = conn.execute(
                "INSERT INTO vehicles (type_name, capacity_kg, refrigerated, fixed_cost, per_km_cost) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (vehicle.type_name, cap, int(refrig), fixed_cost, per_km_cost),
            )
            created_ids.append(cur.fetchone()["id"])
        conn.commit()

    return [
        VehicleOut(id=vid, type_name=vehicle.type_name, capacity_kg=cap,
                   refrigerated=refrig, fixed_cost=fixed_cost, per_km_cost=per_km_cost)
        for vid in created_ids
    ]


@app.get("/vehicles", response_model=List[VehicleOut])
def list_vehicles():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()
    return [
        VehicleOut(
            id=r["id"], type_name=r["type_name"], capacity_kg=r["capacity_kg"],
            refrigerated=bool(r["refrigerated"]), fixed_cost=r["fixed_cost"],
            per_km_cost=r["per_km_cost"],
        )
        for r in rows
    ]


# =========================================================================
# markets
# =========================================================================

@app.post("/markets", response_model=MarketOut)
def create_market(market: MarketIn):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO markets (lat, lng, price, capacity_kg) VALUES (%s, %s, %s, %s) RETURNING id",
            (market.lat, market.lng, json.dumps(market.price), json.dumps(market.capacity_kg)),
        )
        conn.commit()
        mid = cur.fetchone()["id"]

    return MarketOut(id=mid, lat=market.lat, lng=market.lng,
                      price=market.price, capacity_kg=market.capacity_kg)


@app.get("/markets", response_model=List[MarketOut])
def list_markets():
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM markets ORDER BY id").fetchall()
    return [
        MarketOut(id=r["id"], lat=r["lat"], lng=r["lng"],
                  price=json.loads(r["price"]), capacity_kg=json.loads(r["capacity_kg"]))
        for r in rows
    ]


# =========================================================================
# plan compute
# =========================================================================

@app.post("/plan/compute")
def compute_plan(road_circuity: Optional[float] = None, road_distances: bool = True, mode: str = "returns",
                 max_value_sacrifice: float = 0.10, split_rule: str = "kg"):
    """Computes and stores a plan. How distance is measured (stored with the plan as `distance_model`):

    - default: measured ROAD distances between every farmer/market pair (OpenStreetMap via OSRM, cached) so the
      plan itself changes when roads do; if road data is unavailable it falls back to straight lines.
    - road_distances=false: skip the road lookup (legacy straight-line / FARMROUTE_ROAD_CIRCUITY behaviour).
    - road_circuity=k: use a fixed road-km / straight-km factor for every distance (fit one with calibrate_circuity.py).

    What the optimizer aims for (stored in ilo_meta["mode"]):
    - mode=returns (default): maximise farmer value (net return plus the farm-gate value of what is not hauled).
    - mode=spoilage: minimise produce spoiled in transit, giving up at most `max_value_sacrifice` (a fraction,
      default 0.10) of the returns-mode value. Slower: it runs the planner several times.
    """
    if mode not in ("returns", "spoilage"):
        raise HTTPException(400, "mode must be 'returns' or 'spoilage'.")
    if not 0 <= max_value_sacrifice < 1:
        raise HTTPException(400, "max_value_sacrifice must be between 0 and 1 (e.g. 0.10 for 10%).")
    from payout_rules import SPLIT_RULES
    if split_rule not in SPLIT_RULES:
        raise HTTPException(400, f"split_rule must be one of {', '.join(SPLIT_RULES)}.")
    from logistics_lib_v2 import _check_circuity
    if road_circuity is not None:
        try:
            road_circuity = _check_circuity(road_circuity)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
    return _compute_plan_impl(road_circuity, road_distances, mode, max_value_sacrifice, split_rule=split_rule)


def farmer_prices(markets, quotes):
    """The doorstep-price model for a plan. `quotes` is {farmer_id: Rs/kg} for the few farmers whose own trader offered
    less than assumed (approved join-the-pool requests). Those farmers use their quote; every other farmer keeps the
    price the planner always assumed (median mandi price less the farm-gate discount), so one farmer's trader never
    moves anyone else's price. Returns None when there are no quotes, so the optimizer's default path is untouched."""
    if not quotes:
        return None
    from baselines_v3 import FarmgatePrices
    base = FarmgatePrices(markets)
    return FarmgatePrices(markets, price_fn=lambda f: quotes[f.id] if f.id in quotes else base.per_kg(f))


def _compute_plan_impl(road_circuity: Optional[float] = None, road_distances: bool = True, mode: str = "returns",
                       max_value_sacrifice: float = 0.10, farmer_overrides: Optional[dict] = None,
                       split_rule: str = "kg", temp_c: Optional[float] = None,
                       extra_vehicle: Optional[dict] = None, persist: bool = True,
                       input_snapshot: Optional[dict] = None):
    """`farmer_overrides` ({farmer_id: {column: value}}) plans as if those farmer values were already saved, without
    writing them: used to preview and apply farmer change requests. The farmers table is not touched here.
    `temp_c` pins the (simulated DHT22) room temperature instead of drawing a new reading: previews reuse the published
    plan's temperature so they differ from it only by the farmer change, not by temperature noise."""
    if input_snapshot is not None:
        saved_quotes = {int(k): float(v) for k, v in (input_snapshot.get("trader_quotes") or {}).items()}
        farmer_rows = [dict(r, active=True, trader_quote_per_kg=saved_quotes.get(int(r["id"])))
                       for r in input_snapshot.get("farmers", [])]
        vehicle_rows = [dict(r) for r in input_snapshot.get("fleet", [])]
        market_rows = [{**dict(r), "price": json.dumps(r.get("price", {})),
                        "capacity_kg": json.dumps(r.get("capacity_kg", {}))}
                       for r in input_snapshot.get("markets", [])]
    else:
        with get_conn() as conn:
            farmer_rows = conn.execute("SELECT * FROM farmers ORDER BY id").fetchall()
            vehicle_rows = conn.execute("SELECT * FROM vehicles ORDER BY id").fetchall()
            market_rows = conn.execute("SELECT * FROM markets ORDER BY id").fetchall()

    if extra_vehicle:
        # Scenario-only virtual vehicle: it exists only in this in-memory optimizer run.
        next_id = max((int(r["id"]) for r in vehicle_rows), default=0) + 1
        vehicle_rows = list(vehicle_rows) + [{
            "id": next_id, "type_name": extra_vehicle["type_name"],
            "capacity_kg": float(extra_vehicle["capacity_kg"]), "refrigerated": 1,
            "fixed_cost": float(extra_vehicle["fixed_cost"]), "per_km_cost": float(extra_vehicle["per_km_cost"]),
        }]
    if farmer_overrides:
        farmer_rows = [{**r, **farmer_overrides.get(r["id"], {})} for r in farmer_rows]
    # a farmer who cancelled (active = false) keeps their row but is not planned; rejoining flips it back
    everyone = len(farmer_rows)
    farmer_rows = [r for r in farmer_rows if r.get("active", True)]
    # what each farmer's OWN trader offered (set when a join-the-pool request was approved). Only these farmers are
    # priced differently; everyone else keeps the assumed doorstep price.
    quotes = {r["id"]: float(r["trader_quote_per_kg"]) for r in farmer_rows if r.get("trader_quote_per_kg")}
    if not farmer_rows:
        raise HTTPException(400, "No farmers in the database yet -- add some via POST /farmers first."
                            if everyone == 0 else "Every farmer has left the plan, so there is nothing to plan.")
    if not vehicle_rows:
        raise HTTPException(400, "No vehicles in the database yet -- add some via POST /vehicles first.")
    if not market_rows:
        raise HTTPException(400, "No markets in the database yet -- add some via POST /markets first.")

    farmers = [
        LibFarmer(
            id=r["id"], lat=r["lat"], lng=r["lng"], crop=r["crop"], qty_kg=r["qty_kg"],
            ready_hr=r["ready_hr"], deadline_hr=r["deadline_hr"],
            needs_refrigeration=bool(r["needs_refrigeration"]),
        )
        for r in farmer_rows
    ]
    # Fresh Vehicle objects every call -- available_at_hr starts at 0.0 and
    # is mutated in place by the algorithm, so this template is deep-copied
    # independently for each of the three calls below (never shared).
    fleet_template = [
        LibVehicle(
            id=r["id"], type_name=r["type_name"], capacity_kg=r["capacity_kg"],
            refrigerated=bool(r["refrigerated"]), fixed_cost=r["fixed_cost"],
            per_km_cost=r["per_km_cost"], available_at_hr=0.0,
        )
        for r in vehicle_rows
    ]
    markets = [
        LibMarket(
            id=r["id"], lat=r["lat"], lng=r["lng"],
            price=json.loads(r["price"]), capacity_kg=json.loads(r["capacity_kg"]),
        )
        for r in market_rows
    ]

    # How distance is measured for THIS plan. Chosen once, stored with the plan, and replayed by the map.
    if road_circuity is not None:
        model, matrix = {"type": "circuity", "k": road_circuity, "source": "manual"}, None
    else:
        with get_conn() as conn:
            model, matrix = roads.plan_distance_model(conn, farmers, markets, enabled=road_distances)
    from logistics_lib_v2 import road_circuity as _rc, use_road_matrix
    with (use_road_matrix(matrix) if matrix is not None else _rc(model["k"])):
        return _run_plan(farmers, fleet_template, markets, model, mode, max_value_sacrifice, split_rule, quotes,
                         temp_c=temp_c, persist=persist)


def _latest_real_reading():
    """The newest FRESH ESP32 reading posted under temperature_sim.ROOM_POOL_ID, shaped like a simulated reading, or None.
    previous_temp_c is the temperature the previous plan used, so the panel can show the change between computes.
    Any database problem returns None: planning must never fail because the sensor lookup did."""
    import temperature_sim
    try:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT temperature, received_at FROM sensor_readings WHERE pool_id = %s AND received_at IS NOT NULL "
                "ORDER BY received_at DESC LIMIT 1", (temperature_sim.ROOM_POOL_ID,)).fetchone()
            prev_row = conn.execute(
                "SELECT result_realistic_baselines FROM plan_runs WHERE result_realistic_baselines IS NOT NULL "
                "ORDER BY id DESC LIMIT 1").fetchone()
        prev = None
        if prev_row and prev_row["result_realistic_baselines"]:
            prev = ((json.loads(prev_row["result_realistic_baselines"]) or {}).get("temperature") or {}).get("temp_c")
        return temperature_sim.real_reading(row, previous_temp_c=prev)
    except Exception:
        return None


def _run_plan(farmers, fleet_template, markets, model, mode="returns", max_value_sacrifice=0.10, split_rule="kg",
              quotes=None, temp_c=None, persist=True):
    """Takes one DHT22 room-temperature reading per plan and plans with it: unrefrigerated vehicles spoil faster when
    it is warm (logistics_lib_v2.ambient_spoil_factor). The value is the latest fresh reading the ESP32 posted under
    pool id "room" (see _latest_real_reading); with no recent real reading it falls back to the simulated feed."""
    import temperature_sim
    from logistics_lib_v2 import use_ambient_temp
    if temp_c is None:
        reading = _latest_real_reading() or temperature_sim.next_reading()
    else:
        reading = {"temp_c": float(temp_c), "previous_temp_c": None, "sensor": temperature_sim.SENSOR, "simulated": True}
    with use_ambient_temp(reading["temp_c"]):
        return _run_plan_at_temp(farmers, fleet_template, markets, model, mode, max_value_sacrifice, split_rule, quotes,
                                 reading, persist=persist)


def _run_plan_at_temp(farmers, fleet_template, markets, model, mode, max_value_sacrifice, split_rule, quotes, reading, persist=True):
    # Imported lazily here (not at module load) so a problem with
    # algorithms_v2.py or one of its dependencies (numpy/scipy -- see
    # requirements.txt) only breaks this one endpoint, not the whole API.
    try:
        from algorithms_v2 import (
            run_ilo_v2,
            run_individual_transport_v2,
            run_proximity_pooling_v2,
            summarize,
        )
        from ilo_v3 import run_ilo_v3, run_ilo_v3_spoilage_first
        from baselines_v3 import (
            DEFAULT_BEHAVIOUR,
            FARMGATE_DISCOUNT,
            run_farmgate_baseline_v2,
            run_neighbour_pooling_v2,
            run_self_haul_v2,
            summarize_with_farmgate,
        )
    except ImportError as exc:
        raise HTTPException(
            500,
            "Could not import algorithms_v2.py. Make sure its dependencies "
            f"(numpy, scipy -- see requirements.txt) are installed. (import error: {exc})",
        )

    # Exact call pattern from CONTRACT.md: run_ilo_v2 (formerly named
    # run_integrated_logistics_optimization_v2 -- renamed to run_our_system_v2
    # internally, aliased as run_ilo_v2; signature unchanged) takes no
    # capacity ledger; the two baselines each get their own fresh_capacity()
    # ledger; every call gets its own copy.deepcopy(fleet).
    #
    # return_trace=True asks run_ilo_v2 for the same per-crop market-
    # allocation edges it already computes internally (allocate_markets_lp's
    # output) instead of letting _finalize() collapse them into the flat
    # pool_result. This does not change what ILO decides or how -- it's the
    # existing "live sensor-override hook" (see algorithms_v2.py) mechanism,
    # repurposed to also give the visualization layer an exact per-market kg
    # breakdown instead of only the aggregate revenue/cost numbers below.
    # The recommended plan is ILO v3 (ilo_v3.py): value-based planner that only hauls what beats the farm-gate
    # price, merges farmers heading to the same mandi into full trucks, picks the trip set with an exact solver,
    # and returns the best of its own plans and every baseline under identical accounting (meta["chosen"] says
    # which). ILO v2 is still computed, only as a legacy reference under realistic_baselines.
    # Per-farmer doorstep prices (see farmer_prices): None when nobody has a quote, so every plan without one runs
    # exactly the code it always did.
    prices = farmer_prices(markets, quotes)
    pkw = {} if prices is None else {"prices": prices}
    if mode == "spoilage":
        res_ilo, ilo_meta, ilo_trace_json = run_ilo_v3_spoilage_first(
            farmers, fleet_template, markets, max_value_sacrifice=max_value_sacrifice, return_meta=True,
            return_trace=True, split_rule=split_rule, **pkw)
    else:
        res_ilo, ilo_meta, ilo_trace_json = run_ilo_v3(farmers, fleet_template, markets, return_meta=True,
                                                       return_trace=True, split_rule=split_rule, **pkw)
        ilo_meta["mode"] = "returns"
    ilo_meta["split_rule"] = split_rule
    res_ilo_v2 = run_ilo_v2(farmers, copy.deepcopy(fleet_template), markets)
    # The two comparison baselines are the BEHAVIOURAL farmer baselines from baselines_v3.py, not the old
    # strawmen: "individual_transport" = each farmer hires a spot truck to the nearest mandi if it is within
    # reach and clearly pays more than the trader (no profit calculation), else sells at the farm gate;
    # "proximity_pooling" = up to 4 neighbours within 5 km share one hired truck on the same rule. They hire
    # spot vehicles (negative vehicle ids, flagged spot_hire), not the FPO fleet, so the fleet is not used.
    # The old versions are kept under realistic_baselines (legacy_*) for reference. Rational variants
    # (exact economics, hauls only if it beats the farm gate) are the upper-bound yardstick.
    # ILO v3 and the baselines share the same accounting: the empty return leg is charged and spoilage is
    # counted from pickup. (ILO v2, the legacy reference below, does neither, which is why it is not the
    # recommended plan any more.)
    like = dict(pkw)
    sg = ilo_meta.get("safeguard_plans") or {}
    res_ind = sg.get("self_haul_behavioural")
    if res_ind is None:
        res_ind = run_self_haul_v2(farmers, fleet_template, markets, fresh_capacity(markets), **like)

    res_prox = sg.get("neighbour_behavioural")
    if res_prox is None:
        res_prox = run_neighbour_pooling_v2(farmers, fleet_template, markets, fresh_capacity(markets), **like)

    res_selfhaul_rat = sg.get("self_haul_rational")
    if res_selfhaul_rat is None:
        res_selfhaul_rat = run_self_haul_v2(farmers, fleet_template, markets, fresh_capacity(markets),
                                            behaviour=None, **like)

    res_neighbour_rat = sg.get("neighbour_rational")
    if res_neighbour_rat is None:
        res_neighbour_rat = run_neighbour_pooling_v2(farmers, fleet_template, markets, fresh_capacity(markets),
                                                     behaviour=None, **like)

    res_farmgate = sg.get("farm_gate_only")
    if res_farmgate is None:
        res_farmgate = run_farmgate_baseline_v2(farmers, markets)

    res_ind_legacy = run_individual_transport_v2(
        farmers, copy.deepcopy(fleet_template), markets, fresh_capacity(markets)
    )
    res_prox_legacy = run_proximity_pooling_v2(
        farmers, copy.deepcopy(fleet_template), markets, fresh_capacity(markets)
    )

    fs = len(fleet_template)
    # Every summary carries the farm-gate fields: produce a plan did not haul (withheld, no truck, or a farmer
    # who chose the farm gate) is valued at the doorstep price, so net_return_incl_farmgate is the number to
    # compare across approaches. The doorstep price is an ASSUMPTION (FARMGATE_DISCOUNT below the median
    # mandi price); it is echoed in every summary as farmgate_discount so the UI can say so.
    S = lambda res: summarize_with_farmgate(res, farmers, markets, fs, **pkw)  # noqa: E731
    result_payload = {
        "integrated_logistics_optimization": {"pools": res_ilo, "summary": S(res_ilo)},
        "individual_transport": {"pools": res_ind, "summary": S(res_ind)},
        "proximity_pooling": {"pools": res_prox, "summary": S(res_prox)},
    }
    import temperature_sim
    realistic_baselines = {
        "temperature": temperature_sim.describe(
            reading, res_ilo, [{"id": v.id, "refrigerated": v.refrigerated} for v in fleet_template]),
        "assumptions": {"farmgate_discount": FARMGATE_DISCOUNT, "behaviour": dataclasses.asdict(DEFAULT_BEHAVIOUR),
                        "baselines_use_ilo_accounting": False},
        "ilo_meta": ilo_meta,
        "legacy_ilo_v2": {"pools": res_ilo_v2, "summary": S(res_ilo_v2)},
        "farmgate_only": {"pools": res_farmgate, "summary": S(res_farmgate)},
        "self_haul_rational": {"pools": res_selfhaul_rat, "summary": S(res_selfhaul_rat)},
        "neighbour_pooling_rational": {"pools": res_neighbour_rat, "summary": S(res_neighbour_rat)},
        "legacy_individual_transport": {"pools": res_ind_legacy, "summary": S(res_ind_legacy)},
        "legacy_proximity_pooling": {"pools": res_prox_legacy, "summary": S(res_prox_legacy)},
    }

    input_snapshot = {
        "distance_model": model,
        "farmers": [f.__dict__ for f in farmers],
        "fleet": [
            {"id": v.id, "type_name": v.type_name, "capacity_kg": v.capacity_kg,
             "refrigerated": v.refrigerated, "fixed_cost": v.fixed_cost, "per_km_cost": v.per_km_cost}
            for v in fleet_template
        ],
        "markets": [
            {"id": m.id, "lat": m.lat, "lng": m.lng, "price": m.price, "capacity_kg": m.capacity_kg}
            for m in markets
        ],
        # only present when some farmer's own trader quote priced them; advisor.py reads it so cards agree with the plan
        **({"trader_quotes": {str(k): v for k, v in quotes.items()}} if quotes else {}),
    }

    if not persist:
        return {"distance_model": model, **result_payload, "realistic_baselines": realistic_baselines}

    created_at = datetime.datetime.utcnow().isoformat()
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO plan_runs "
            "(created_at, input_snapshot, result_integrated_logistics_optimization, "
            " result_individual_transport, result_proximity_pooling, result_ilo_trace, "
            " result_realistic_baselines) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (
                created_at,
                json.dumps(input_snapshot),
                json.dumps(result_payload["integrated_logistics_optimization"]),
                json.dumps(result_payload["individual_transport"]),
                json.dumps(result_payload["proximity_pooling"]),
                json.dumps(ilo_trace_json),
                json.dumps(realistic_baselines),
            ),
        )
        conn.commit()
        plan_id = cur.fetchone()["id"]

    return {"id": plan_id, "created_at": created_at, "distance_model": model, **result_payload,
            "realistic_baselines": realistic_baselines}


@app.post("/copilot/chat")
def logistics_copilot(body: dict):
    """Read-only logistics copilot. All data access and scenario computation stay server-side."""
    question = str(body.get("message", "")).strip()[:500]
    if not question:
        raise HTTPException(422, "Enter a question.")
    q = question.lower()
    allowed = {"get_plan_summary", "get_sensor_incidents", "get_farmer_status",
               "compare_plans", "get_payout_details", "simulate_reefer_vehicle"}
    selected_tool = None
    farmer_id = None
    if any(k in q for k in ("refrigerated vehicle", "reefer", "what if", "add another vehicle", "scenario")):
        selected_tool = "simulate_reefer_vehicle"
    elif any(k in q for k in ("not assigned", "unassigned", "no vehicle", "capacity constraint")):
        selected_tool = "get_plan_summary"
    elif chat_llm.is_configured():
        try:
            response = chat_llm._post({
                "model": os.environ["OPENROUTER_MODEL"], "temperature": 0, "max_tokens": 120,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "Choose exactly one read-only tool. Return JSON only: "
                     "{\"tool\":\"get_plan_summary|get_sensor_incidents|get_farmer_status|compare_plans|get_payout_details|simulate_reefer_vehicle\","
                     "\"farmer_id\":integer_or_null}. Never propose or perform operational changes."},
                    {"role": "user", "content": question},
                ],
            })
            parsed = json.loads(response["choices"][0]["message"].get("content", "{}"))
            if parsed.get("tool") in allowed:
                selected_tool = parsed["tool"]
            farmer_id = parsed.get("farmer_id")
        except Exception:
            selected_tool = None

    if selected_tool is None:
        if any(k in q for k in ("sensor", "temperature", "alert", "incident", "cold chain", "vehicle 2")):
            selected_tool = "get_sensor_incidents"
        elif any(k in q for k in ("compare", "alternative", "previous plan", "difference", "diff")):
            selected_tool = "compare_plans"
        elif any(k in q for k in ("payout", "payment", "earning")):
            selected_tool = "get_payout_details"
        elif any(k in q for k in ("not assigned", "unassigned", "no vehicle", "capacity constraint")):
            selected_tool = "get_plan_summary"
        elif re.search(r"\bfarmers?\s*#?\s*\d+\b", q):
            selected_tool = "get_farmer_status"
        else:
            selected_tool = "get_plan_summary"

    try:
        with get_conn() as conn:
            latest = conn.execute(
                "SELECT id, created_at, input_snapshot, result_integrated_logistics_optimization, result_realistic_baselines "
                "FROM plan_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()

        if selected_tool == "get_sensor_incidents":
            with get_conn() as conn:
                plan_id = _watched_plan_id(conn)
                coldchain.scan(conn, plan_id, get_plan)
                conn.commit()
                incidents = coldchain.list_incidents(conn, "active", plan_id)
            critical = [x for x in incidents if x.get("severity") == "critical"]
            lines = [f"Vehicle {x.get('vehicle_id')} has an active {x.get('severity')} {x.get('kind')} incident: "
                     f"{(x.get('details') or {}).get('explanation') or x.get('kind')}." for x in incidents]
            answer = " ".join(lines) if lines else "There are no active cold-chain incidents on the published plan."
            result = {"tool": selected_tool, "incidents": incidents, "active_count": len(incidents),
                      "critical_count": len(critical)}

        elif selected_tool == "get_farmer_status":
            match = re.search(r"farmers?\s*#?\s*(\d+)", q) or re.search(r"\b(\d{1,8})\b", q)
            fid = int(farmer_id or (match.group(1) if match else 0))
            with get_conn() as conn:
                row = conn.execute("SELECT id, crop, qty_kg, ready_hr, deadline_hr, needs_refrigeration FROM farmers WHERE id = %s", (fid,)).fetchone()
            allocation = None
            if latest:
                payload = json.loads(latest["result_integrated_logistics_optimization"] or "{}")
                for pool in payload.get("pools", []):
                    if fid in (pool.get("farmer_ids") or []) and pool.get("vehicle_id") is not None:
                        allocation = {"plan_id": latest["id"], "vehicle_id": pool.get("vehicle_id"),
                                      "pool_id": pool.get("pool_id"), "total_qty_kg": pool.get("total_qty_kg")}
                        break
            if not row:
                answer = f"Farmer {fid} was not found in the current farmer records."
            elif allocation:
                answer = (f"Farmer {fid} ({row['crop']}, {row['qty_kg']:g} kg) is assigned to vehicle "
                          f"{allocation['vehicle_id']} in plan {allocation['plan_id']}.")
            else:
                reasons = []
                if latest:
                    payload = json.loads(latest["result_integrated_logistics_optimization"] or "{}")
                    for pool in payload.get("pools", []):
                        if fid in (pool.get("farmer_ids") or []) and pool.get("vehicle_id") is None and pool.get("no_truck_reason"):
                            reasons.append(str(pool["no_truck_reason"]))
                reason = reasons[0] if reasons else "The saved plan has no vehicle allocation recorded for this farmer; inspect capacity, timing and refrigeration constraints."
                answer = f"Farmer {fid} is not assigned a vehicle. Recorded reason: {reason}"
            result = {"tool": selected_tool, "farmer": dict(row) if row else None, "allocation": allocation,
                      "unassigned_reason": None if allocation else (reason if row else None)}

        elif selected_tool == "compare_plans":
            with get_conn() as conn:
                rows = conn.execute("SELECT id, created_at, input_snapshot, result_integrated_logistics_optimization "
                                    "FROM plan_runs ORDER BY id DESC LIMIT 2").fetchall()
            plans = []
            for r in reversed(rows):
                snap = json.loads(r["input_snapshot"] or "{}")
                payload = json.loads(r["result_integrated_logistics_optimization"] or "{}")
                summary = payload.get("summary", {})
                plans.append({"plan_id": r["id"], "created_at": r["created_at"], "summary": summary,
                              "farmers": len(snap.get("farmers", [])), "vehicles": len(snap.get("fleet", []))})
            if len(plans) < 2:
                answer = "Only one saved plan is available, so there is not yet a second plan to compare."
                diff = {}
            else:
                a, b = plans[0]["summary"], plans[1]["summary"]
                keys = sorted(set(a) | set(b))
                diff = {k: {"older": a.get(k), "newer": b.get(k),
                            "change": (b.get(k) - a.get(k)) if isinstance(a.get(k), (int, float)) and isinstance(b.get(k), (int, float)) else None}
                        for k in keys if a.get(k) != b.get(k)}
                answer = f"Compared plan {plans[0]['plan_id']} with plan {plans[1]['plan_id']}. "
                answer += ("The saved summary metrics differ in " + ", ".join(diff.keys()) + "."
                           if diff else "Their saved summary metrics are identical.")
            result = {"tool": selected_tool, "plans": plans, "diff": diff}

        elif selected_tool == "get_payout_details":
            if latest:
                statements = advisor.payout_statements(get_plan(latest["id"]))
                payouts = statements if isinstance(statements, list) else statements.get("statements", [])
                total = sum(float(x.get("farmer_receives", x.get("payout", 0)) or 0) for x in payouts if isinstance(x, dict))
                answer = f"Retrieved {len(payouts)} payout estimates for plan {latest['id']}."
                result = {"tool": selected_tool, "plan_id": latest["id"], "payouts": payouts, "estimated_total": total}
            else:
                answer = "No saved plan is available, so payout estimates cannot be retrieved."
                result = {"tool": selected_tool, "payouts": []}

        elif selected_tool == "simulate_reefer_vehicle":
            if not latest:
                answer = "There is no saved plan to use as the scenario baseline."
                result = {"tool": selected_tool, "scenario_available": False}
            else:
                snapshot = json.loads(latest["input_snapshot"] or "{}")
                meta = (json.loads(latest["result_realistic_baselines"] or "{}").get("ilo_meta") or {})
                model = snapshot.get("distance_model") or {}
                temp = ((json.loads(latest["result_realistic_baselines"] or "{}").get("temperature") or {}).get("temp_c"))
                scenario = _compute_plan_impl(
                    road_circuity=model.get("k") if model.get("type") == "circuity" else None,
                    road_distances=model.get("type") != "circuity",
                    mode=meta.get("mode", "returns") if meta.get("mode") in ("returns", "spoilage") else "returns",
                    temp_c=temp,
                    extra_vehicle={"type_name": "reefer_van", "capacity_kg": 1000, "fixed_cost": 1300, "per_km_cost": 21},
                    persist=False,
                    input_snapshot=snapshot,
                )
                base_summary = json.loads(latest["result_integrated_logistics_optimization"] or "{}").get("summary", {})
                scenario_summary = (scenario.get("integrated_logistics_optimization") or {}).get("summary", {})
                metric_diff = {}
                for key in sorted(set(base_summary) | set(scenario_summary)):
                    before, after = base_summary.get(key), scenario_summary.get(key)
                    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
                        metric_diff[key] = {"baseline": before, "scenario": after, "change": round(after - before, 3)}
                answer = ("Ran the existing optimizer against the exact saved plan inputs with one virtual 1,000 kg refrigerated van. "
                          "This is a read-only simulation; no vehicle, farmer record or plan was saved. "
                          f"Changed numeric summary metrics: {metric_diff if metric_diff else 'No numeric summary differences were exposed by the planner.'}")
                result = {"tool": selected_tool, "baseline_plan_id": latest["id"], "virtual_vehicle": "reefer_van (1,000 kg)",
                          "baseline_summary": base_summary, "scenario_summary": scenario_summary,
                          "metric_diff": metric_diff, "simulation_saved": False}
        else:
            if not latest:
                answer = "No logistics plan has been computed yet."
                result = {"tool": selected_tool, "summary": {}, "unassigned_farmers": []}
            else:
                payload = json.loads(latest["result_integrated_logistics_optimization"] or "{}")
                snapshot = json.loads(latest["input_snapshot"] or "{}")
                pools = payload.get("pools", [])
                assigned = {int(fid) for pool in pools if pool.get("vehicle_id") is not None
                            for fid in (pool.get("farmer_ids") or [])}
                farmer_rows = snapshot.get("farmers", [])
                unassigned = [f for f in farmer_rows if int(f.get("id", -1)) not in assigned]
                reason_by_farmer = {}
                for pool in pools:
                    if pool.get("vehicle_id") is None and pool.get("no_truck_reason"):
                        for fid in pool.get("farmer_ids") or []:
                            reason_by_farmer[int(fid)] = str(pool["no_truck_reason"])
                details = [{"farmer_id": f.get("id"),
                            "reason": reason_by_farmer.get(int(f.get("id", -1)),
                                "The saved planner output did not include a specific reason for this farmer.")}
                           for f in unassigned]
                summary = payload.get("summary", {})
                answer = (f"Plan {latest['id']} contains {len(farmer_rows)} farmers and {len(snapshot.get('fleet', []))} vehicles. "
                          f"{len(assigned)} farmers are assigned and {len(unassigned)} are not assigned. ")
                if details:
                    counts = {}
                    for item in details:
                        reason = item["reason"]
                        counts[reason] = counts.get(reason, 0) + 1
                    common = sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:3]
                    answer += " Recorded reasons: " + "; ".join(
                        f"{reason} ({count} farmer(s))" for reason, count in common
                    ) + "."
                    if any("did not include a specific reason" in item["reason"] for item in details):
                        answer += " For those without a recorded reason, review their time window, vehicle capacity and refrigeration requirement."
                else:
                    answer += "All farmers in the saved input have a vehicle assignment."
                result = {"tool": selected_tool, "plan_id": latest["id"], "summary": summary,
                          "assigned_count": len(assigned), "unassigned_count": len(unassigned),
                          "unassigned_farmers": details}
        return {"answer": answer, "tool": result, "tool_result": result, "read_only": True}
    except HTTPException:
        raise
    except Exception as exc:
        logging.getLogger("farmroute.copilot").exception("logistics copilot tool failed")
        raise HTTPException(503, "The requested logistics information is temporarily unavailable.") from exc


@app.get("/plan/{plan_id}")
def get_plan(plan_id: int):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()

    if row is None:
        raise HTTPException(404, f"No plan run with id {plan_id}")

    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "input_snapshot": json.loads(row["input_snapshot"]),
        "integrated_logistics_optimization": json.loads(row["result_integrated_logistics_optimization"]),
        "individual_transport": json.loads(row["result_individual_transport"]),
        "proximity_pooling": json.loads(row["result_proximity_pooling"]),
        # NULL on plan runs saved before realistic baselines existed.
        "realistic_baselines": (json.loads(row["result_realistic_baselines"])
                                 if row["result_realistic_baselines"] else None),
    }


def _straight_viz_payload(row, conn) -> dict:
    """Plan row -> the adapter's visualization payload (straight-line geometry, no road shapes yet).
    Distances and timings are computed under the distance model the plan was optimized with."""
    input_snapshot = json.loads(row["input_snapshot"])
    results_by_algo = {
        "integrated_logistics_optimization": json.loads(row["result_integrated_logistics_optimization"]),
        "individual_transport": json.loads(row["result_individual_transport"]),
        "proximity_pooling": json.loads(row["result_proximity_pooling"]),
    }
    # Older rows (from before result_ilo_trace existed) have NULL here --
    # build_plan_visualization() handles that by simply not offering an
    # exact per-market breakdown for ILO on those plans.
    raw_trace = row["result_ilo_trace"]
    ilo_trace = json.loads(raw_trace) if raw_trace else None
    with roads.distance_context(conn, input_snapshot):
        payload = build_plan_visualization(input_snapshot, results_by_algo, ilo_trace=ilo_trace)
    model = input_snapshot.get("distance_model") or {"type": "straight", "k": 1.0}
    payload["distanceModel"] = model
    for sol in payload["solutions"].values():
        for r in sol["routes"]:
            r["distanceBasis"] = model["type"]
    return payload


@app.get("/plan/{plan_id}/visualization")
def get_plan_visualization(plan_id: int):
    """Adapter endpoint (see visualization_adapter.py): the same stored plan
    run as GET /plan/{plan_id}, reshaped into one payload the map/simulation
    frontend can consume directly -- farmers/vehicles/markets/routes/
    simulation events/summary per algorithm, so the frontend never has to
    know about pools, fleets, or LP allocation edges itself. Nothing here
    is recomputed by the optimizer; it's a pure reshape of what
    /plan/compute already produced and stored.

    Routes whose real-road geometry is already cached (see roads.py) carry
    roadLegs / roadCoordinates and geometry="road"; the rest stay straight
    lines, and payload["roads"]["pending"] says how many each algorithm still lacks."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"No plan run with id {plan_id}")
        payload = _straight_viz_payload(row, conn)
        roads.attach_cached(conn, payload)
    return {"id": row["id"], "created_at": row["created_at"], **payload}


@app.post("/plan/{plan_id}/roads")
def resolve_plan_roads(plan_id: int, algo: str = "integrated_logistics_optimization", budget_s: float = 15.0):
    """Fetches real-road geometry for one algorithm's routes of a stored plan and caches it.
    Does as many routes as fit in `budget_s` seconds (capped at 25); the frontend calls this
    repeatedly until `pending` is 0. Display only: nothing here touches the optimizer or its numbers."""
    if algo not in ALGO_KEYS:
        raise HTTPException(400, f"Unknown algorithm '{algo}'. Use one of: {', '.join(ALGO_KEYS)}")
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"No plan run with id {plan_id}")
        solution = _straight_viz_payload(row, conn)["solutions"][algo]
        out = roads.resolve_pending(conn, solution, budget_s=max(1.0, min(budget_s, 25.0)))
    return {"algo": algo, **out}


# =========================================================================
# plan advisors (read-only views over a stored plan; see advisor.py)
# =========================================================================

@app.get("/plan/{plan_id}/fleet-advice")
def plan_fleet_advice(plan_id: int):
    """What one extra vehicle of each class is worth to this plan (the solver's LP shadow value)."""
    plan = get_plan(plan_id)
    ilo_meta = (plan["realistic_baselines"] or {}).get("ilo_meta")
    return advisor.fleet_advice(plan["input_snapshot"], plan["integrated_logistics_optimization"], ilo_meta)


@app.post("/plan/{plan_id}/quote-check")
def plan_quote_check(plan_id: int, body: QuoteCheckIn):
    """A trader's doorstep offer for one farmer vs that farmer's take-home from the planned trip."""
    plan = get_plan(plan_id)
    try:
        return advisor.quote_check(plan, body.farmer_id, body.quote_per_kg)
    except KeyError:
        raise HTTPException(404, f"Farmer {body.farmer_id} is not part of plan {plan_id}.")


@app.get("/plan/{plan_id}/payout")
def plan_payout(plan_id: int):
    """Every farmer's payout statement; the totals add up to the plan's farmer value."""
    return advisor.payout_statements(get_plan(plan_id))


@app.get("/plan/{plan_id}/fairness")
def plan_fairness(plan_id: int):
    """Who gains from this plan and by how much: share of farmers gaining, spread of gains, who gets nothing."""
    return advisor.fairness_metrics(get_plan(plan_id))


@app.get("/plan/{plan_id}/fleet-usage")
def plan_fleet_usage(plan_id: int):
    """Vehicles dispatched vs idle, average load as % of capacity, spot-hired trips, and why any pool got no truck."""
    return advisor.fleet_usage(get_plan(plan_id))


@app.get("/plan/{plan_id}/payout/{farmer_id}")
def plan_farmer_payout(plan_id: int, farmer_id: int):
    out = advisor.payout_statements(get_plan(plan_id))
    st = next((s for s in out["statements"] if s["farmer_id"] == farmer_id), None)
    if st is None:
        raise HTTPException(404, f"Farmer {farmer_id} is not part of plan {plan_id}.")
    return st


@app.get("/plan/{plan_id}/diff/{old_plan_id}")
def plan_diff(plan_id: int, old_plan_id: int):
    """What changed for whom between an older plan and this one (only changed farmers need a message)."""
    return advisor.diff_plans(get_plan(old_plan_id), get_plan(plan_id))


@app.get("/plan/{plan_id}/explain")
def plan_explain(plan_id: int, old_plan_id: Optional[int] = None, farmer_id: Optional[int] = None):
    """Why the plan looks the way it does (see explain.py): per-farmer reasons for the vehicle, mandi or no haul, how
    refrigeration shaped it, pools nobody could serve (escalated to the operator), and what changed since a previous
    plan. old_plan_id defaults to the plan computed just before this one. Built only from the stored plan."""
    plan = get_plan(plan_id)
    if old_plan_id is None:
        with get_conn() as conn:
            prev = conn.execute("SELECT id FROM plan_runs WHERE id < %s ORDER BY id DESC LIMIT 1", (plan_id,)).fetchone()
        old_plan_id = prev["id"] if prev else None
    old = get_plan(old_plan_id) if old_plan_id is not None else None
    try:
        out = explain.explain_plan(plan, old, farmer_id)
    except KeyError:
        raise HTTPException(404, f"Farmer {farmer_id} is not part of plan {plan_id}.")
    return {"plan_id": plan_id, "compared_with_plan_id": old_plan_id, **out}


@app.get("/plan/{plan_id}/driver-sheet/{vehicle_id}")
def plan_driver_sheet(plan_id: int, vehicle_id: int):
    """One vehicle's trips in order (stops, planned arrival times, kg to collect, map links) for the driver."""
    plan = get_plan(plan_id)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()
        solution = _straight_viz_payload(row, conn)["solutions"]["integrated_logistics_optimization"]
    try:
        return advisor.driver_sheet(plan, solution, vehicle_id)
    except KeyError:
        raise HTTPException(404, f"Vehicle {vehicle_id} has no trips in plan {plan_id}.")


@app.get("/plan/{plan_id}/impact")
def plan_impact(plan_id: int):
    """kg moved to mandi, rupees gained vs doing nothing, km and CO2 saved by pooling (assumptions echoed)."""
    plan = get_plan(plan_id)
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()
        routes = _straight_viz_payload(row, conn)["solutions"]["integrated_logistics_optimization"]["routes"]
        with roads.distance_context(conn, plan["input_snapshot"]):
            return advisor.impact(plan, routes)


# =========================================================================
# farmer portal: PINs, publishing, and the farmer's own card (see auth.py)
# =========================================================================

@app.post("/farmers/pins")
def issue_pins(response: Response, only_missing: bool = True):
    """Issue PINs for every farmer (or only those without one). The PINs are returned ONCE here and stored only
    as hashes; hand them out and do not keep the response. Re-issuing replaces the old PIN and logs that farmer out."""
    response.headers["Cache-Control"] = "no-store"
    with get_conn() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM farmers ORDER BY id").fetchall()]
        have = {r["farmer_id"] for r in conn.execute("SELECT farmer_id FROM farmer_credentials").fetchall()}
        out = [{"farmer_id": fid, "pin": auth.set_pin(conn, fid)} for fid in ids if not (only_missing and fid in have)]
        conn.commit()
    return {"issued": len(out), "pins": out}


@app.get("/farmers/pins")
def pin_status(response: Response):
    """Who has a PIN, when it was issued, and whether the farmer is locked out right now. The PIN itself is NOT here
    (and cannot be: only salted hashes are stored); re-issue one to get a new PIN, shown once."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.datetime.now(datetime.timezone.utc).timestamp()
    with get_conn() as conn:
        farmers = [r["id"] for r in conn.execute("SELECT id FROM farmers ORDER BY id").fetchall()]
        creds = {r["farmer_id"]: r for r in conn.execute(
            "SELECT farmer_id, created_at, failed_attempts, locked_until FROM farmer_credentials").fetchall()}
    rows = []
    for fid in farmers:
        c = creds.get(fid)
        rows.append({"farmer_id": fid, "has_pin": c is not None,
                     "issued_at": float(c["created_at"]) if c else None,
                     "locked": bool(c and float(c["locked_until"]) > now),
                     "failed_attempts": int(c["failed_attempts"]) if c else 0})
    return {"farmers": len(farmers), "with_pin": sum(r["has_pin"] for r in rows), "rows": rows}


@app.post("/farmers/{farmer_id}/pin")
def issue_pin(farmer_id: int, response: Response):
    """A fresh PIN for one farmer (also clears a lockout). Returned once."""
    response.headers["Cache-Control"] = "no-store"
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM farmers WHERE id = %s", (farmer_id,)).fetchone() is None:
            raise HTTPException(404, f"No farmer with id {farmer_id}")
        pin = auth.set_pin(conn, farmer_id)
        conn.commit()
    return {"farmer_id": farmer_id, "pin": pin}


@app.post("/plan/{plan_id}/publish")
def publish_plan(plan_id: int, background: BackgroundTasks):
    """Make this plan the one farmers see. Cards are built now, once; the previous published plan is kept so each
    farmer's card can say what changed for them. Farmers never see unpublished plans."""
    plan = get_plan(plan_id)
    published_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM plan_runs WHERE id = %s", (plan_id,)).fetchone()
        solution = _straight_viz_payload(row, conn)["solutions"]["integrated_logistics_optimization"]
        cur = conn.execute("SELECT plan_id, previous_plan_id FROM published_plan WHERE id = 1").fetchone()
        prev_id = None if cur is None else (cur["plan_id"] if cur["plan_id"] != plan_id else cur["previous_plan_id"])
        prev_plan = None
        if prev_id is not None:
            try:
                prev_plan = get_plan(prev_id)
            except HTTPException:
                prev_id = None
        cards = advisor.farmer_cards(plan, solution, published_at, prev_plan, os.environ.get("FPO_PHONE") or None)
        conn.execute(
            "INSERT INTO published_plan (id, plan_id, previous_plan_id, published_at, cards) VALUES (1, %s, %s, %s, %s) "
            "ON CONFLICT (id) DO UPDATE SET plan_id = EXCLUDED.plan_id, previous_plan_id = EXCLUDED.previous_plan_id, "
            "published_at = EXCLUDED.published_at, cards = EXCLUDED.cards",
            (plan_id, prev_id, published_at, json.dumps(cards)))
        have = {r["farmer_id"] for r in conn.execute("SELECT farmer_id FROM farmer_credentials").fetchall()}
        conn.commit()
    # SMS / WhatsApp: farmers with a verified number whose card changed (everyone with a number when nothing was
    # published before). Sent after this response, so a slow or failing provider never holds up or breaks publishing.
    targets = phones.plan_targets(cards, only_changed=cur is not None)
    background.add_task(phones.send_batch, targets, plan_id)
    # Web Push to the farmers' phones: same rule (changed cards only), same background task treatment.
    push_targets = push.plan_targets(cards, only_changed=cur is not None)
    background.add_task(push.send_batch, push_targets, plan_id)
    prov = notify.describe_providers()
    return {"plan_id": plan_id, "previous_plan_id": prev_id, "published_at": published_at, "farmers": len(cards),
            "farmers_without_pin": sorted(set(cards) - have),
            "farmers_with_changes": sum(1 for c in cards.values() if c["changed"]),
            "phone_updates": {"farmers_messaged": len(targets), "sms": prov["sms"]["provider"],
                              "whatsapp": prov["whatsapp"]["provider"],
                              "dry_run": not (prov["sms"]["live"] or prov["whatsapp"]["live"])},
            "push_updates": {"enabled": push.enabled(), "devices_notified": len(push_targets)}}


@app.get("/published")
def get_published():
    with get_conn() as conn:
        r = conn.execute("SELECT plan_id, previous_plan_id, published_at, cards FROM published_plan WHERE id = 1").fetchone()
    if r is None:
        return {"published": False}
    return {"published": True, "plan_id": r["plan_id"], "previous_plan_id": r["previous_plan_id"],
            "published_at": r["published_at"], "farmers": len(json.loads(r["cards"]))}


@app.get("/published/cards")
def get_published_cards(response: Response):
    """Every published farmer card, for the admin console's printable cards (farmers without a phone). Admin-only
    like the rest of the admin routes; farmers never reach it (they only get their own card from /farmer/me).
    Cards hold no PINs."""
    response.headers["Cache-Control"] = "no-store"
    with get_conn() as conn:
        r = conn.execute("SELECT plan_id, published_at, cards FROM published_plan WHERE id = 1").fetchone()
    if r is None:
        raise HTTPException(404, "No plan has been published yet.")
    cards = json.loads(r["cards"])
    return {"plan_id": r["plan_id"], "published_at": r["published_at"],
            "cards": [cards[k] for k in sorted(cards, key=int)]}


@app.delete("/published")
def unpublish():
    with get_conn() as conn:
        conn.execute("DELETE FROM published_plan WHERE id = 1")
        conn.commit()
    return {"published": False}


@app.post("/farmer/login")
def farmer_login(body: LoginIn):
    token = auth.login(body.farmer_id, body.pin)
    return {"token": token, "token_type": "bearer", "expires_in": auth.TOKEN_TTL_S}


@app.get("/farmer/me")
def farmer_me(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    """The logged-in farmer's own card from the published plan. There is deliberately no id parameter: the id
    comes only from the verified token."""
    response.headers["Cache-Control"] = "private, no-cache"
    with get_conn() as conn:
        r = conn.execute("SELECT cards FROM published_plan WHERE id = 1").fetchone()
    if r is None:
        raise HTTPException(404, "No plan has been published yet.")
    card = json.loads(r["cards"]).get(str(farmer_id))
    if card is None:
        with get_conn() as conn:
            row = conn.execute("SELECT active FROM farmers WHERE id = %s", (farmer_id,)).fetchone()
        if row is None or row["active"]:
            raise HTTPException(404, "You are not part of the published plan.")
        # they left the plan (cancel approved): a small card so the app can say so and offer to rejoin
        card = {"farmer_id": farmer_id, "status": "withdrawn", "fpo_phone": os.environ.get("FPO_PHONE") or None}
    card["phone"] = phones.status(farmer_id)       # lets the app ask for a number only when there is none
    card["consent"] = consent.state(farmer_id)     # lets the app ask before the first AI message, and keep asking only when the notice changes
    with get_conn() as conn:                       # a calm note when the vehicle carrying their produce has a temperature problem being handled
        card["alert"] = coldchain.farmer_alert(conn, farmer_id, change_requests.published_plan_id(conn))
    return card


# ---- privacy and consent (consent.py). The farmer id is always the token's, never a parameter.
@app.get("/farmer/consent")
def farmer_consent(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    response.headers["Cache-Control"] = "no-store"
    return {**consent.state(farmer_id), "notice": consent.NOTICE}


@app.post("/farmer/consent")
def farmer_consent_set(body: ConsentIn, farmer_id: int = Depends(auth.current_farmer)):
    return consent.record(farmer_id, body.version, body.ai, body.voice)


@app.delete("/farmer/consent")
def farmer_consent_withdraw(farmer_id: int = Depends(auth.current_farmer)):
    """Withdraws every consent and deletes this farmer's chat memory. Their plan and payout are not touched."""
    return consent.withdraw(farmer_id)


@app.get("/consents")
def admin_consents():
    """Admin: how many farmers have allowed AI / voice, declined, withdrawn or need to be asked again."""
    return consent.summary()


@app.get("/farmer/push/key")
def farmer_push_key():
    """The public VAPID key the browser needs to subscribe. Not secret; no login needed. enabled=false: keys not set."""
    return {"enabled": push.enabled(), "public_key": push.public_key() or None}


@app.get("/farmer/push")
def farmer_push_status(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    response.headers["Cache-Control"] = "no-store"
    return push.status(farmer_id)


@app.post("/farmer/push/subscribe")
def farmer_push_subscribe(body: PushSubscribeIn, farmer_id: int = Depends(auth.current_farmer)):
    return push.subscribe(farmer_id, body.subscription, body.lang)


@app.post("/farmer/push/unsubscribe")
def farmer_push_unsubscribe(body: PushUnsubscribeIn, farmer_id: int = Depends(auth.current_farmer)):
    return push.unsubscribe(farmer_id, body.endpoint)


@app.get("/farmer/phone")
def farmer_phone(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    response.headers["Cache-Control"] = "no-store"
    return phones.status(farmer_id)


@app.post("/farmer/phone/start")
def farmer_phone_start(body: PhoneStartIn, response: Response, farmer_id: int = Depends(auth.current_farmer)):
    """Texts a 6-digit code to the number. Nothing is stored against the farmer until /farmer/phone/verify."""
    response.headers["Cache-Control"] = "no-store"
    return phones.start(farmer_id, body.phone, body.lang)


@app.post("/farmer/phone/verify")
def farmer_phone_verify(body: PhoneVerifyIn, background: BackgroundTasks, response: Response,
                        farmer_id: int = Depends(auth.current_farmer)):
    """Stores the number if the code is right, then sends the farmer their current plan once."""
    response.headers["Cache-Control"] = "no-store"
    st = phones.verify(farmer_id, body.code)
    background.add_task(phones.send_welcome, farmer_id)
    return st


@app.delete("/farmer/phone")
def farmer_phone_remove(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    """The farmer stops SMS / WhatsApp updates: their number is deleted."""
    response.headers["Cache-Control"] = "no-store"
    phones.remove(farmer_id)
    return phones.status(farmer_id)


# ---- admin side of phone numbers (not under /farmer/, so the admin token is required)
@app.get("/farmers/phones")
def admin_phones(response: Response):
    """Who has a number (masked), how sending is configured, the last messages. Full numbers are never returned."""
    response.headers["Cache-Control"] = "no-store"
    return phones.summary()


@app.delete("/farmers/phones")
def admin_reset_phones(confirm: bool = False):
    """Clears EVERY stored phone number. Farmers are asked for theirs again the next time they open the app.
    Needs ?confirm=true so a stray request cannot do it."""
    if not confirm:
        raise HTTPException(400, "Add ?confirm=true to clear every stored phone number.")
    return {"cleared": phones.reset_all()}


@app.delete("/farmers/{farmer_id}/phone")
def admin_clear_phone(farmer_id: int):
    return {"cleared": phones.remove(farmer_id)}


# =========================================================================
# farmer change requests (see change_requests.py): chat in, admin decides, plan recomputed
# =========================================================================

@app.exception_handler(change_requests.RequestNotFound)
def _request_not_found(request: Request, exc: change_requests.RequestNotFound):
    msg = exc.args[0] if exc.args and isinstance(exc.args[0], str) else "No such request."
    return JSONResponse({"detail": msg}, status_code=404)


@app.exception_handler(change_requests.RequestConflict)
def _request_conflict(request: Request, exc: change_requests.RequestConflict):
    return JSONResponse({"detail": str(exc), "code": exc.code}, status_code=409)


@app.post("/farmer/chat")
def farmer_chat(body: ChatIn, farmer_id: int = Depends(auth.current_farmer)):
    """The farmer's message (or the form fallback) -> what we understood, to confirm. Always one of `status`:
    confirm (a draft was saved: show `changes`, then POST /farmer/requests/{request_id}/confirm), clarify (the
    LLM needs one more fact), invalid (the numbers do not make a sensible plan), llm_unavailable (use the form).
    The chat remembers the last few turns for ten minutes, so an answer to a clarifying question is understood.
    The farmer id is the token's, never the body's or the LLM's. Nothing here changes any plan."""
    with get_conn() as conn:
        if not change_requests.window_open(conn):
            raise HTTPException(409, "Changes are closed right now. Please call your FPO.")
        if change_requests.published_plan_id(conn) is None:
            raise HTTPException(409, "No plan has been published yet, so there is nothing to change.")
        current = change_requests.with_card(change_requests.fetch_current(conn, farmer_id),
                                            change_requests.published_card(conn, farmer_id))
        clock = change_requests.get_clock(conn)
        history = change_requests.load_context(conn, farmer_id) if body.message is not None else []
    if current is None:
        raise HTTPException(404, "You are not part of this plan.")
    if body.structured is None and not consent.ai_allowed(farmer_id):
        # free text goes to an AI service, so it needs the farmer's yes. The form never does, so it stays open.
        return JSONResponse({"detail": "Please allow the AI assistant first, or use the form.", "code": "consent_required"},
                            status_code=403)
    if not change_requests.rate_limit_ok(farmer_id):
        raise HTTPException(429, "Too many messages. Please wait a while, or call your FPO.",
                            headers={"Retry-After": "3600"})
    def remember(assistant_json: str):      # keep this exchange so the next message can build on it
        if body.message is None:
            return
        turns = history + [{"role": "user", "content": body.message}, {"role": "assistant", "content": assistant_json}]
        with get_conn() as conn:
            change_requests.save_context(conn, farmer_id, turns)
            conn.commit()

    if body.structured is not None:
        parse, raw = body.structured, "[form]"
    else:
        try:
            parse, raw = chat_llm.parse_message(body.message, current, history, clock.today), body.message
        except chat_llm.LLMUnavailable:
            return {"status": "llm_unavailable",
                    "message": "I could not read that right now. Please use the form instead."}
    if not parse.changes and not parse.participation and not parse.pool_join:
        remember(parse.model_dump_json())
        return {"status": "clarify", "code": "llm" if parse.clarify else "empty", "message": parse.clarify or
                "I can only help change your quantity, ready time, deadline, whether you sell, or join the pooling if your trader pays less. What would you like to do?"}
    try:
        proposed = change_requests.resolve(parse, current, clock)
    except ChangeError as e:
        # tell the model what the app said, as if it had asked, so "make it 200 then" is understood
        remember(change_requests.ChangeParse(clarify=str(e)[:200]).model_dump_json())
        return {"status": "invalid", "code": e.code, "params": e.params, "message": str(e)}
    with get_conn() as conn:
        request_id = change_requests.create_draft(conn, farmer_id, raw, parse, current, proposed)
        conn.commit()
    remember(parse.model_dump_json())
    return {"status": "confirm", "request_id": request_id, "changes": change_requests.change_lines(current, proposed),
            "summary": change_requests.summary(current, proposed)}


@app.post("/farmer/offline-requests")
def sync_offline_farmer_request(body: dict, farmer_id: int = Depends(auth.current_farmer)):
    """Atomically claim an idempotency key, create and confirm the request, and persist its ID.
    The whole operation is one database transaction, so concurrent syncs cannot create duplicates."""
    client_id = str(body.get("client_request_id", "")).strip()
    if not client_id or len(client_id) > 120:
        raise HTTPException(422, "A valid client_request_id is required.")
    try:
        submitted_at = float(body.get("submitted_at"))
        if not (time.time() - 31 * 86400 <= submitted_at <= time.time() + 300):
            raise ValueError()
        structured = body.get("structured")
        chat_body = ChatIn.model_validate({"structured": structured})
    except Exception as exc:
        raise HTTPException(422, "The offline request or its submission timestamp is invalid.") from exc

    conflict_reason = None
    try:
        with get_conn() as conn:
            # Reserve the key inside the same transaction as request creation. A concurrent insert blocks
            # on the unique key until this transaction commits or rolls back.
            claimed = conn.execute(
                "INSERT INTO offline_request_sync (farmer_id, client_request_id, request_id, created_at) "
                "VALUES (%s, %s, NULL, %s) ON CONFLICT (farmer_id, client_request_id) DO NOTHING RETURNING client_request_id",
                (farmer_id, client_id, submitted_at),
            ).fetchone()
            if not claimed:
                saved = conn.execute(
                    "SELECT request_id FROM offline_request_sync WHERE farmer_id = %s AND client_request_id = %s",
                    (farmer_id, client_id),
                ).fetchone()
                if saved and saved["request_id"] is not None:
                    return {"status": "synced", "request_id": saved["request_id"], "duplicate": True}
                raise HTTPException(503, "This request is still synchronizing. Please retry shortly.")

            if not change_requests.window_open(conn):
                raise change_requests.RequestConflict("Changes are closed right now. Please call your FPO.", "closed")
            if change_requests.published_plan_id(conn) is None:
                raise change_requests.RequestConflict("No plan has been published yet.", "no_plan")

            submitted_dt = datetime.datetime.fromtimestamp(submitted_at, datetime.timezone.utc)
            current = change_requests.with_card(
                change_requests.fetch_current(conn, farmer_id),
                change_requests.published_card(conn, farmer_id),
            )
            if current is None:
                raise change_requests.RequestConflict("You are not part of the current plan.", "not_in_plan")
            clock = change_requests.get_clock(conn, submitted_dt)
            proposed = change_requests.resolve(chat_body.structured, current, clock)
            request_id = change_requests.create_draft(
                conn, farmer_id, "[offline form]", chat_body.structured, current, proposed
            )
            change_requests.confirm(conn, farmer_id, request_id)
            conn.execute(
                "UPDATE offline_request_sync SET request_id = %s WHERE farmer_id = %s AND client_request_id = %s",
                (request_id, farmer_id, client_id),
            )
            conn.commit()
            return {"status": "synced", "request_id": request_id, "duplicate": False}
    except change_requests.RequestConflict as exc:
        conflict_reason = str(exc)
    except change_requests.ChangeError as exc:
        conflict_reason = str(exc)
    except HTTPException:
        raise
    except Exception:
        logging.getLogger("farmroute.offline").exception("offline request sync failed")
        raise HTTPException(503, "The request could not be synchronized. It remains saved on this phone.")

    # Persist an operator-visible conflict separately after rolling back the request transaction.
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO offline_request_conflicts (farmer_id, client_request_id, submitted_at, structured, reason, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (farmer_id, client_request_id) DO NOTHING",
            (farmer_id, client_id, submitted_at, json.dumps(structured), conflict_reason, time.time()),
        )
        conn.commit()
    raise HTTPException(409, conflict_reason or "The request needs FPO review.")


@app.get("/offline-request-conflicts")
def admin_offline_request_conflicts(status: str = "open"):
    """Operator queue for offline submissions that could not be safely reconciled."""
    if status not in ("open", "all"):
        raise HTTPException(400, "status must be open or all.")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, farmer_id, client_request_id, submitted_at, structured, reason, created_at, status "
            "FROM offline_request_conflicts WHERE (%s = 'all' OR status = 'open') ORDER BY created_at DESC LIMIT 200",
            (status,),
        ).fetchall()
    return {"conflicts": [{**dict(r), "structured": json.loads(r["structured"])} for r in rows]}


@app.post("/offline-request-conflicts/{conflict_id}/reviewed")
def admin_mark_offline_conflict_reviewed(conflict_id: int):
    with get_conn() as conn:
        row = conn.execute(
            "UPDATE offline_request_conflicts SET status = 'reviewed' WHERE id = %s AND status = 'open' RETURNING id",
            (conflict_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "No open offline conflict with that ID.")
        conn.commit()
    return {"id": conflict_id, "status": "reviewed"}


@app.post("/farmer/requests/{request_id}/confirm")
def farmer_confirm_request(request_id: int, farmer_id: int = Depends(auth.current_farmer)):
    with get_conn() as conn:
        if not change_requests.window_open(conn):
            raise change_requests.RequestConflict("Changes are closed right now. Please call your FPO.", "closed")
        out = change_requests.confirm(conn, farmer_id, request_id)
        conn.commit()
    return out


@app.post("/farmer/requests/{request_id}/withdraw")
def farmer_withdraw_request(request_id: int, farmer_id: int = Depends(auth.current_farmer)):
    with get_conn() as conn:
        out = change_requests.withdraw(conn, farmer_id, request_id)
        conn.commit()
    return out


@app.get("/farmer/requests")
def farmer_requests(response: Response, farmer_id: int = Depends(auth.current_farmer)):
    """This farmer's own latest requests and where each stands."""
    response.headers["Cache-Control"] = "private, no-cache"
    with get_conn() as conn:
        out = change_requests.list_for_farmer(conn, farmer_id)
        conn.commit()
    return {"requests": out}


def _replan_options(plan: dict) -> dict:
    """compute options that plan the way `plan` was planned (mode, and how distance was measured), so a preview
    differs from the published plan only by the farmer change, not by a different setting."""
    meta = (plan.get("realistic_baselines") or {}).get("ilo_meta") or {}
    model = (plan.get("input_snapshot") or {}).get("distance_model") or {}
    opts = {"mode": meta["mode"] if meta.get("mode") in ("returns", "spoilage") else "returns"}
    temp = ((plan.get("realistic_baselines") or {}).get("temperature") or {}).get("temp_c")
    if isinstance(temp, (int, float)):
        opts["temp_c"] = temp
    if isinstance(meta.get("max_value_sacrifice"), (int, float)):
        opts["max_value_sacrifice"] = meta["max_value_sacrifice"]
    if meta.get("split_rule") in ("kg", "cost_aware"):
        opts["split_rule"] = meta["split_rule"]
    if model.get("type") == "circuity" and model.get("source") == "manual":
        opts["road_circuity"] = model["k"]
    elif "switched off" in (model.get("note") or ""):
        opts["road_distances"] = False
    return opts


def _published_id_or_409(conn) -> int:
    pid = change_requests.published_plan_id(conn)
    if pid is None:
        raise HTTPException(409, "No plan has been published yet.")
    return pid


# ---- assisted farmer mode: an operator makes a request for a farmer who cannot (or would rather not) use the app.
# Same steps as the farmer's own: draft -> read back to the farmer -> their agreement -> waits for approval in the
# queue below, marked as made by the operator. Nothing here changes a plan.
@app.get("/assist/farmer/{farmer_id}")
def assist_farmer(farmer_id: int):
    """What the operator needs on screen before typing: this farmer's current numbers, and whether the AI may read
    what is typed for them. No phone number or PIN."""
    with get_conn() as conn:
        cur = change_requests.fetch_current(conn, farmer_id)
        if cur is None:
            raise HTTPException(404, f"Farmer {farmer_id} is not in the plan data.")
        crop = conn.execute("SELECT crop FROM farmers WHERE id = %s", (farmer_id,)).fetchone()["crop"]
        waiting = [r for r in change_requests.list_for_farmer(conn, farmer_id) if r["status"] == "pending"]
        out = {"farmer_id": farmer_id, "crop": crop, "active": cur["active"],
               "current": {"qty": change_requests.fmt_value("qty_kg", cur["qty_kg"]),
                           "ready": change_requests.fmt_value("ready_hr", cur["ready_hr"]),
                           "deadline": change_requests.fmt_value("deadline_hr", cur["deadline_hr"])},
               "window_open": change_requests.window_open(conn),
               "published_plan_id": change_requests.published_plan_id(conn),
               "waiting": waiting}
        conn.commit()
    out["ai_allowed"] = consent.ai_allowed(farmer_id)
    return out


@app.post("/assist/preview")
def assist_preview(body: AssistIn):
    """Understand what the operator typed (or the form they filled) for this farmer. Like POST /farmer/chat: `status`
    is confirm (a draft was saved: read `read_back` to the farmer, then POST /assist/{request_id}/confirm), clarify,
    invalid or llm_unavailable (use the form). Free text goes to an AI service, so it needs the farmer's yes: either
    already given in the app or said now (`farmer_allows_ai`), which is recorded like any other."""
    fid = body.farmer_id
    with get_conn() as conn:
        if not change_requests.window_open(conn):
            raise HTTPException(409, "Changes are closed right now.")
        if change_requests.published_plan_id(conn) is None:
            raise HTTPException(409, "No plan has been published yet, so there is nothing to change.")
        current = change_requests.with_card(change_requests.fetch_current(conn, fid), change_requests.published_card(conn, fid))
        clock = change_requests.get_clock(conn)
    if current is None:
        raise HTTPException(404, f"Farmer {fid} is not part of this plan.")
    if body.structured is None and not consent.ai_allowed(fid):
        if not body.farmer_allows_ai:
            return JSONResponse({"detail": "Ask the farmer if the AI assistant may read what you type, or use the form.",
                                 "code": "consent_required"}, status_code=403)
        consent.record_assisted(fid)
    if body.structured is not None:
        parse, raw = body.structured, "[form]"
    else:
        try:
            parse, raw = chat_llm.parse_message(body.message, current, [], clock.today), body.message
        except chat_llm.LLMUnavailable:
            return {"status": "llm_unavailable", "message": "The AI could not read that right now. Use the form instead."}
    if not parse.changes and not parse.participation and not parse.pool_join:
        return {"status": "clarify", "code": "llm" if parse.clarify else "empty", "message": parse.clarify or
                "I can only change quantity, ready time, deadline, whether the farmer sells, or join the pooling if their trader pays less."}
    try:
        proposed = change_requests.resolve(parse, current, clock)
    except ChangeError as e:
        return {"status": "invalid", "code": e.code, "params": e.params, "message": str(e)}
    with get_conn() as conn:
        request_id = change_requests.create_draft(conn, fid, raw, parse, current, proposed, assisted_by=body.operator)
        conn.commit()
    return {"status": "confirm", "request_id": request_id, "farmer_id": fid, "assisted_by": body.operator,
            "changes": change_requests.change_lines(current, proposed), "summary": change_requests.summary(current, proposed),
            "read_back": change_requests.read_back(current, proposed)}


@app.post("/assist/{request_id}/confirm")
def assist_confirm(request_id: int, body: AssistConfirmIn):
    """The farmer heard the read-back and agreed (`how`: read_back_in_person or read_back_by_phone). The request now
    waits for approval like any other, marked as made by the operator, with how and when the farmer agreed."""
    with get_conn() as conn:
        if not change_requests.window_open(conn):
            raise change_requests.RequestConflict("Changes are closed right now.", "closed")
        out = change_requests.confirm(conn, change_requests.request_owner(conn, request_id), request_id, assisted_how=body.how)
        conn.commit()
    return out


@app.post("/assist/{request_id}/cancel")
def assist_cancel(request_id: int):
    """The farmer did not agree, or the operator made a mistake: throw the draft away."""
    with get_conn() as conn:
        change_requests.discard_assisted_draft(conn, request_id)
        conn.commit()
    return {"id": request_id, "status": "discarded"}


@app.get("/change-requests")
def list_change_requests(status: str = "pending"):
    if status not in change_requests.STATUSES:
        raise HTTPException(400, f"status must be one of {list(change_requests.STATUSES)}")
    with get_conn() as conn:
        out = change_requests.list_by_status(conn, status)
        info = {"window_open": change_requests.window_open(conn),
                "published_plan_id": change_requests.published_plan_id(conn),
                "plan_day": change_requests.effective_plan_day(conn).isoformat(),
                "today": change_requests.local_today().isoformat()}
        conn.commit()
    return {"requests": out, **info}


@app.post("/change-requests/preview")
def preview_change_requests(body: IdsIn):
    """What the published plan would become if these requests were approved. Computes a new, unpublished plan with
    the farmers' new values applied in memory; no farmer row and no published plan changes. `collateral` lists
    farmers who did not ask for anything but are moved anyway."""
    with get_conn() as conn:
        rows = change_requests.load_pending(conn, body.ids)
        base_id = _published_id_or_409(conn)
    base = get_plan(base_id)
    overrides = change_requests.overrides_of(rows)
    plan = _compute_plan_impl(**_replan_options(base), farmer_overrides=overrides)
    diff = advisor.diff_plans(base, get_plan(plan["id"]))
    collateral = [c for c in diff["changed"] if c["farmer_id"] not in overrides]
    return {"base_plan_id": base_id, "preview_plan_id": plan["id"], "requested_farmer_ids": sorted(overrides),
            "diff": diff, "collateral_count": len(collateral)}


@app.post("/change-requests/approve")
def approve_change_requests(body: ApproveIn, background: BackgroundTasks):
    """Approve one or several requests with one recompute and one publish. Refused (409) if the published plan is
    no longer `base_plan_id`. Order: compute with the new values, then in one transaction save them and mark the
    requests approved, then publish (which messages only the farmers whose card changed). If publish fails after
    the save, publishing the returned plan_id again finishes the job."""
    with get_conn() as conn:
        rows = change_requests.load_pending(conn, body.ids)
        if _published_id_or_409(conn) != body.base_plan_id:
            raise change_requests.RequestConflict(
                "The published plan changed since you previewed. Preview again before approving.")
    base = get_plan(body.base_plan_id)
    plan = _compute_plan_impl(**_replan_options(base), farmer_overrides=change_requests.overrides_of(rows))
    with get_conn() as conn:
        change_requests.apply_approved(conn, rows, plan["id"], body.base_plan_id)
        conn.commit()
    published = publish_plan(plan["id"], background)
    diff = advisor.diff_plans(base, get_plan(plan["id"]))
    return {"approved": sorted(r["id"] for r in rows), "plan_id": plan["id"], "published": published,
            "farmers_changed": diff["farmers_changed"]}


@app.post("/change-requests/{request_id}/reject")
def reject_change_request(request_id: int, body: RejectIn):
    with get_conn() as conn:
        change_requests.reject(conn, request_id, body.reason_code)
        conn.commit()
    return {"id": request_id, "status": "rejected", "reason_code": body.reason_code}


def _window_state(conn) -> dict:
    is_open, stored = change_requests.get_window(conn)
    return {"is_open": is_open, "plan_day": stored, "effective_plan_day": change_requests.effective_plan_day(conn).isoformat(),
            "today": change_requests.local_today().isoformat()}


@app.get("/change-window")
def get_change_window():
    """Whether farmers may send requests, and what calendar date hour 0 of the plan means (`plan_day`: the admin's
    choice or null; `effective_plan_day`: what is used, which is the day the plan was published when null)."""
    with get_conn() as conn:
        return _window_state(conn)


@app.put("/change-window")
def put_change_window(body: WindowIn):
    with get_conn() as conn:
        kw = {}
        if "is_open" in body.model_fields_set:
            kw["is_open"] = body.is_open
        if "plan_day" in body.model_fields_set:
            kw["plan_day"] = body.plan_day
        change_requests.set_window(conn, **kw)
        conn.commit()
        return _window_state(conn)


# =========================================================================
# WhatsApp Cloud API (Without WABA ID)
# =========================================================================

@app.get("/api/whatsapp/health")
def whatsapp_health():
    """Returns safe WhatsApp Cloud API configuration information without exposing secrets."""
    return whatsapp_service.get_health_status()


@app.get("/api/whatsapp/webhook")
@app.get("/webhook/whatsapp")
def whatsapp_webhook_verification(request: Request):
    """Meta webhook verification endpoint. Responds with hub.challenge when token matches."""
    params = request.query_params
    mode = params.get("hub.mode")
    verify_token = params.get("hub.verify_token")
    challenge = params.get("hub.challenge")

    valid, result = whatsapp_service.verify_webhook(mode, verify_token, challenge)
    if valid:
        return Response(content=result, media_type="text/plain")
    raise HTTPException(403, result)


@app.post("/api/whatsapp/webhook")
@app.post("/webhook/whatsapp")
async def whatsapp_webhook_events(request: Request):
    """Receives and processes incoming WhatsApp message status updates (sent, delivered, read, failed)."""
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload")

    updates = whatsapp_service.process_webhook_event(data)
    for u in updates:
        try:
            with get_conn() as conn:
                err = u.get("error") or {}
                conn.execute(
                    "INSERT INTO whatsapp_delivery_statuses (message_id, status, recipient_id, error_code, error_message, timestamp, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (message_id, status) DO NOTHING",
                    (u["message_id"], u["status"], u.get("recipient_id"), err.get("code"), err.get("details") or err.get("title"), u["timestamp"], u["processed_at"])
                )
                conn.commit()
        except Exception:
            pass

    return {"status": "ok", "processed": len(updates)}


@app.get("/api/whatsapp/statuses")
def whatsapp_statuses():
    """Lists recently received WhatsApp message delivery status updates."""
    return {"statuses": whatsapp_service.get_stored_statuses(50)}


@app.post("/api/whatsapp/send-otp")
def whatsapp_send_otp(body: WhatsAppOtpIn):
    """Direct WhatsApp OTP sender using the Authentication template (without WABA ID)."""
    ok, detail, msg_id = whatsapp_service.send_otp(body.to, body.code, body.lang)
    if not ok:
        raise HTTPException(502, f"WhatsApp OTP sending failed: {detail}")
    return {"sent": True, "detail": detail, "message_id": msg_id}


@app.post("/api/whatsapp/notify/plan-activation")
def whatsapp_notify_plan_activation(body: PlanActivationIn):
    """Sends plan activation utility notification without WABA ID."""
    ok, detail, msg_id = whatsapp_service.send_plan_activation(
        body.to, body.customer_name, body.plan_name, body.valid_until, body.lang
    )
    if not ok:
        raise HTTPException(502, f"WhatsApp notification failed: {detail}")
    return {"sent": True, "detail": detail, "message_id": msg_id}


@app.post("/api/whatsapp/notify/subscription-renewal")
def whatsapp_notify_subscription_renewal(body: SubscriptionRenewalIn):
    """Sends subscription renewal notification without WABA ID."""
    ok, detail, msg_id = whatsapp_service.send_subscription_renewal(
        body.to, body.customer_name, body.plan_name, body.valid_until, body.lang
    )
    if not ok:
        raise HTTPException(502, f"WhatsApp notification failed: {detail}")
    return {"sent": True, "detail": detail, "message_id": msg_id}


@app.post("/api/whatsapp/notify/payment-confirmation")
def whatsapp_notify_payment_confirmation(body: PaymentConfirmationIn):
    """Sends payment confirmation notification without WABA ID."""
    ok, detail, msg_id = whatsapp_service.send_payment_confirmation(
        body.to, body.customer_name, body.amount, body.plan_name, body.lang
    )
    if not ok:
        raise HTTPException(502, f"WhatsApp notification failed: {detail}")
    return {"sent": True, "detail": detail, "message_id": msg_id}


# =========================================================================
# sensors
# =========================================================================

@app.post("/sensors/reading", response_model=SensorReadingOut)
def post_sensor_reading(reading: SensorReadingIn):
    with get_conn() as conn:
        cur = conn.execute(
            "INSERT INTO sensor_readings (pool_id, temperature, humidity, timestamp, received_at) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (reading.pool_id, reading.temperature, reading.humidity, reading.timestamp, time.time()),
        )
        conn.commit()
        rid = cur.fetchone()["id"]
        if reading.pool_id == "room":   # the plan-feeding node posts every few seconds: keep only the last day
            conn.execute("DELETE FROM sensor_readings WHERE pool_id = 'room' AND received_at < %s", (time.time() - 86400,))
            conn.commit()
        vehicle = re.fullmatch(r"(\d+):(\d+)", reading.pool_id)
        if vehicle:                     # a vehicle's own sensor: check that vehicle now. Ingest must never fail because of the check.
            conn.execute("DELETE FROM sensor_readings WHERE pool_id = %s AND received_at < %s", (reading.pool_id, time.time() - 3 * 86400))
            conn.commit()
            try:
                if int(vehicle.group(1)) == change_requests.published_plan_id(conn):
                    coldchain.scan(conn, int(vehicle.group(1)), get_plan, only_vehicle=int(vehicle.group(2)))
                conn.commit()
            except Exception:           # noqa: BLE001
                conn.rollback()
                logging.getLogger("farmroute").exception("cold-chain check failed for %s", reading.pool_id)

    return SensorReadingOut(id=rid, **reading.model_dump())


# =========================================================================
# cold chain (coldchain.py): per-vehicle temperature watch on the published plan, and the operator's decisions
# =========================================================================

def _watched_plan_id(conn) -> int:
    pid = change_requests.published_plan_id(conn)
    if pid is None:
        raise HTTPException(409, "No plan has been published yet, so there are no vehicles to watch.")
    return pid


@app.get("/coldchain/limits")
def coldchain_limits():
    """Each crop's safe-temperature limit (C): yours if you set one, else the starting default. Rule-based watch, not a model."""
    with get_conn() as conn:
        return {"limits": coldchain.load_limits(conn), "stale_after_s": coldchain.STALE_S, "lookback_s": coldchain.LOOKBACK_S,
                "critical_over_c": coldchain.CRITICAL_OVER_C, "critical_degree_hours": coldchain.CRITICAL_DEGREE_HOURS}


@app.put("/coldchain/limits")
def coldchain_set_limit(body: LimitIn):
    with get_conn() as conn:
        coldchain.set_limit(conn, body.crop, body.max_c)
        conn.commit()
        return {"limits": coldchain.load_limits(conn)}


@app.delete("/coldchain/limits/{crop}")
def coldchain_reset_limit(crop: str):
    with get_conn() as conn:
        coldchain.reset_limit(conn, crop)
        conn.commit()
        return {"limits": coldchain.load_limits(conn)}


@app.post("/coldchain/scan")
def coldchain_scan():
    """Read every watched vehicle's sensor now and open, refresh or close incidents. Schedule this (about once a
    minute) if nobody has the dashboard open: a sensor that has gone silent is only noticed when a scan runs."""
    with get_conn() as conn:
        out = coldchain.scan(conn, _watched_plan_id(conn), get_plan)
        conn.commit()
        return out


@app.get("/coldchain/overview")
def coldchain_overview():
    """Every watched vehicle's status right now (this runs a scan first, so the page is never stale)."""
    return coldchain_scan()


@app.get("/coldchain/incidents")
def coldchain_incidents(status: str = "active"):
    with get_conn() as conn:
        return {"incidents": coldchain.list_incidents(conn, status), "reject_reasons": list(coldchain.REJECT_REASONS)}


@app.get("/coldchain/incidents/{incident_id}")
def coldchain_incident(incident_id: int):
    with get_conn() as conn:
        return coldchain.get_incident(conn, incident_id)


@app.post("/coldchain/incidents/{incident_id}/decide")
def coldchain_decide(incident_id: int, body: IncidentDecisionIn):
    """approve (accept the recommendations, or only the ones in `accepted`), reject (reason_code required) or escalate
    (note required). Records who and when. Nothing about any plan or vehicle changes by itself."""
    with get_conn() as conn:
        out = coldchain.decide(conn, incident_id, body.decision, body.operator, body.note, body.reason_code, body.accepted)
        conn.commit()
        return out


@app.post("/coldchain/incidents/{incident_id}/summary")
def coldchain_summary(incident_id: int, body: IncidentSummaryIn):
    """An AI-written two-or-three sentence summary, on request. It sees only numbers and recommendations (no farmer
    ids or names), may use no number that is not in them, and never replaces the facts shown beside it."""
    with get_conn() as conn:
        inc = coldchain.get_incident(conn, incident_id)
    try:
        text = chat_llm.summarize_incident(coldchain.summary_facts(inc))
    except chat_llm.LLMUnavailable as e:
        raise HTTPException(503, "The AI summary is not available right now. The analysis shown is complete without it.") from e
    with get_conn() as conn:
        out = coldchain.attach_ai_summary(conn, incident_id, text, body.operator)
        conn.commit()
        return out


@app.get("/sensors/readings", response_model=List[SensorReadingOut])
def list_sensor_readings(pool_id: str | None = None):
    """Added for the IoT panel (section 16 of the visualization brief) --
    /sensors/reading (POST) existed with nothing to read it back with.
    Optional pool_id filter matches the "<plan_id>:<vehicle_id>" convention
    noted in schemas.py, but that convention is a frontend/hardware choice
    this endpoint doesn't enforce, so an exact string match against
    whatever was posted is all it does."""
    with get_conn() as conn:
        if pool_id is not None:
            rows = conn.execute(
                "SELECT * FROM sensor_readings WHERE pool_id = %s ORDER BY timestamp", (pool_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM sensor_readings ORDER BY timestamp").fetchall()
    return [
        SensorReadingOut(id=r["id"], pool_id=r["pool_id"], temperature=r["temperature"],
                          humidity=r["humidity"], timestamp=r["timestamp"])
        for r in rows
    ]


# =========================================================================
# admin
# =========================================================================

@app.post("/reset")
def reset_data():
    """Clears every farmer, vehicle, market, plan run and sensor reading --
    for starting a fresh demo without shelling into the backend to delete
    the database by hand. Resets the id counters too, so a fresh load
    afterwards gets clean IDs starting from 1."""
    tables = ("sensor_readings", "plan_runs", "farmers", "vehicles", "markets",
              "farmer_credentials", "published_plan", "farmer_phones", "phone_otps", "notification_log", "push_subscriptions",
              "change_requests", "change_window", "chat_context", "farmer_consent_log",
              "cold_chain_incidents", "cold_chain_incident_events", "offline_request_sync",
              "offline_request_conflicts")
    with get_conn() as conn:
        cleared = {}
        for table in tables:
            cleared[table] = conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
        conn.execute(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY")
        conn.commit()
    return {"cleared": cleared}
