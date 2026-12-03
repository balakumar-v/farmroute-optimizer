"""
explain.py -- WHY the plan looks the way it does, in plain language. Read-only, like advisor.py.

Every sentence is built from numbers already stored with the plan (pools, input snapshot, ilo_meta, payout
statements). There is no LLM here and nothing is re-optimised, so an explanation can never disagree with the plan
it describes.

  explain_plan(plan, old_plan=None, farmer_id=None)
      summary        counts of hauled / farm-gate / unserved farmers, and which planner strategy won and by how much
      refrigeration  how cold-chain needs shaped the allocation
      needs_operator pools nobody could serve, with the constraint that blocked them (escalated, never invented)
      farmers        one entry per farmer: why this vehicle, why this mandi, or why no haul
      changes        (only when old_plan is given) what moved since that plan and the input change that caused it

Input shapes are the ones GET /plan/{id} returns.
"""
import advisor

_EPS = 1e-6
_MOVE_KG = 1.0            # a farmer's quantity must move by at least this to count as an input change
_MOVE_PRICE = 0.01        # a mandi price must move by at least this (Rs/kg)

_STRATEGY = {
    "A:ilo_pools": "pool-and-route planner",
    "B:set_partition": "exact trip-set solver",
    "B0:set_partition_fleet_blind": "exact trip-set solver (fleet-blind)",
    "fallback:farm_gate_only": "everyone sells at the farm gate (no hauling)",
    "fallback:self_haul_rational": "each farmer hauls alone when it pays",
    "fallback:neighbour_rational": "neighbours share a hired truck when it pays",
    "fallback:self_haul_behavioural": "farmers haul alone by rule of thumb",
    "fallback:neighbour_behavioural": "neighbours share a hired truck by rule of thumb",
}


def _label(key):
    return _STRATEGY.get(key, key)


def _inr(x):
    return f"Rs {x:,.0f}"


def _vehicle_text(pool, fleet):
    """('Vehicle 3 (truck_2t, 2,000 kg)', capacity, refrigerated) for the pool's vehicle, hired or owned."""
    if pool.get("spot_hire"):
        spec = pool.get("vehicle_spec") or {}
        name, cap, ref = "A hired truck", float(spec.get("capacity_kg") or 0), bool(spec.get("refrigerated"))
    else:
        v = fleet.get(pool["vehicle_id"]) or {}
        name = f"Vehicle {pool['vehicle_id']} ({v.get('type_name', 'vehicle')})"
        cap, ref = float(v.get("capacity_kg") or 0), bool(v.get("refrigerated"))
    return f"{name}, {cap:,.0f} kg{', refrigerated' if ref else ''}", cap, ref


def _strategy(plan):
    """Which planner won, and by how much over the next-best candidate."""
    meta = (plan.get("realistic_baselines") or {}).get("ilo_meta") or {}
    chosen, values = meta.get("chosen"), meta.get("plan_values") or {}
    out = {"chosen": chosen, "label": _label(chosen) if chosen else None, "mode": meta.get("mode"),
           "chosen_value_inr": None, "runner_up": None, "margin_inr": None, "text": None}
    if not chosen or chosen not in values:
        return out
    out["chosen_value_inr"] = float(values[chosen])
    rest = {k: float(v) for k, v in values.items() if k != chosen}
    text = f"Chosen plan: {out['label']}, worth {_inr(out['chosen_value_inr'])} to farmers."
    if rest:
        k2 = max(rest, key=rest.get)
        out["runner_up"] = {"key": k2, "label": _label(k2), "value_inr": rest[k2]}
        out["margin_inr"] = out["chosen_value_inr"] - rest[k2]
        text += (f" Next best was {out['runner_up']['label']} at {_inr(rest[k2])}"
                 f" ({_inr(out['margin_inr'])} less).")
    out["text"] = text
    return out


def _refrigeration(plan, fleet, farmers, pools):
    need = {f["id"] for f in farmers if f.get("needs_refrigeration")}
    reefers = [v for v in fleet.values() if v["refrigerated"]]
    on_reefer = on_plain = unserved = farmgate = 0
    for p in pools:
        members = need & set(p["farmer_ids"])
        if not members:
            continue
        if p["vehicle_id"] is None:
            if p.get("unserved_no_vehicle_kg", 0.0) > _EPS:
                unserved += len(members)
            else:
                farmgate += len(members)
        elif _vehicle_text(p, fleet)[2]:
            on_reefer += len(members)
        else:
            on_plain += len(members)
    temp = ((plan.get("realistic_baselines") or {}).get("temperature") or {}).get("temp_c")
    parts = [f"{len(need)} of {len(farmers)} farmers need refrigeration; the fleet has {len(reefers)} refrigerated "
             f"vehicle{'s' if len(reefers) != 1 else ''}."]
    if need:
        parts.append(f"{on_reefer} ride refrigerated trucks"
                     + (f", {on_plain} ride non-refrigerated ones" if on_plain else "")
                     + (f", {unserved} got no truck" if unserved else "")
                     + (f", {farmgate} sell at the farm gate" if farmgate else "") + ".")
    if on_plain:
        parts.append("Non-refrigerated trips carrying produce that needs cold storage are a spoilage risk.")
    if temp is not None:
        parts.append(f"Planning used a room temperature of {temp:.1f} C; unrefrigerated trucks spoil produce faster when it is warm.")
    return {"need_refrigeration": len(need), "refrigerated_vehicles": len(reefers), "on_refrigerated": on_reefer,
            "on_non_refrigerated": on_plain, "unserved": unserved, "farmgate": farmgate, "ambient_temp_c": temp,
            "text": " ".join(parts)}


def _market_text(pool, crop, markets):
    """Which mandi(s) the trip sells at and how that crop's price there ranks among all mandis."""
    prices = {m["id"]: m["price"].get(crop) for m in markets if m["price"].get(crop) is not None}
    ranked = sorted(prices, key=prices.get, reverse=True)
    parts = []
    for mid in pool["markets_used"]:
        if mid not in prices:
            parts.append(f"Mandi {mid}")
            continue
        rank = ranked.index(mid) + 1
        parts.append(f"Mandi {mid} pays Rs {prices[mid]:.2f}/kg for {crop} (price rank {rank} of {len(ranked)})")
    text = "; ".join(parts)
    if ranked and pool["markets_used"] and ranked[0] not in pool["markets_used"]:
        text += (f". Mandi {ranked[0]} pays the most (Rs {prices[ranked[0]]:.2f}/kg) but was not used: the plan "
                 f"trades price against distance, spoilage and each mandi's capacity for the crop")
    return text


def _farmer_entry(f, pool, st, fleet, markets, strategy_key, trips_dropped):
    fid, status = f["id"], st["status"]
    doorstep = next(l["value"] for l in st["lines"] if l["key"] == "doorstep_per_kg")
    entry = {"farmer_id": fid, "crop": f["crop"], "qty_kg": f["qty_kg"], "status": status,
             "needs_refrigeration": bool(f.get("needs_refrigeration")), "payout_inr": st["total_inr"],
             "headline": None, "reasons": [], "needs_operator": False}
    r = entry["reasons"]
    if status == "hauled":
        vtext, cap, ref = _vehicle_text(pool, fleet)
        pool_kg, n = pool["total_qty_kg"], len(pool["farmer_ids"])
        entry["headline"] = f"Hauled on {vtext.split(',')[0]}"
        r.append({"topic": "vehicle", "text":
                  f"{vtext} carries {pool_kg:,.0f} kg for {n} farmer{'s' if n != 1 else ''}"
                  + (f" ({100 * pool_kg / cap:.0f}% full)" if cap else "") + "."})
        if f.get("needs_refrigeration"):
            r.append({"topic": "refrigeration", "text":
                      "This produce needs refrigeration and the vehicle is refrigerated." if ref else
                      "This produce needs refrigeration but the vehicle is NOT refrigerated: spoilage risk."})
        elif ref:
            r.append({"topic": "refrigeration", "text": "This produce does not need refrigeration; the vehicle is refrigerated anyway."})
        if pool.get("dispatch_hr") is not None:
            r.append({"topic": "timing", "text":
                      f"The trip leaves at hour {pool['dispatch_hr']:.1f}; this farmer's produce is ready from hour "
                      f"{f['ready_hr']:.1f} and must be sold by hour {f['deadline_hr']:.1f}."})
        if pool["markets_used"]:
            r.append({"topic": "market", "text": _market_text(pool, f["crop"], markets) + "."})
        gain = st["total_inr"] - next(l["value"] for l in st["lines"] if l["key"] == "doorstep_value")
        r.append({"topic": "economics", "text":
                  f"Hauling pays {_inr(st['total_inr'])} against {_inr(st['total_inr'] - gain)} at the doorstep "
                  f"(Rs {doorstep:.2f}/kg assumed): {_inr(gain)} {'more' if gain >= 0 else 'less'}."})
        if pool.get("spoilage_loss_kg", 0) > _EPS:
            r.append({"topic": "spoilage", "text": f"Expected spoilage on this trip: {pool['spoilage_loss_kg']:.1f} kg."})
    elif status == "unserved":
        entry["needs_operator"] = True
        entry["headline"] = "Wanted a truck, none could take this load"
        r.append({"topic": "constraint", "text": pool.get("no_truck_reason") or "No vehicle could take this pool."})
        if pool.get("infeasible"):
            r.append({"topic": "infeasible", "text": "The planner marked this pool infeasible."})
        r.append({"topic": "escalation", "text":
                  "Sent to the operator: the plan does not invent a truck. Add a suitable vehicle or contact the farmer."})
    else:
        entry["headline"] = "Sold at the farm gate (not hauled)"
        best = max((m["price"].get(f["crop"], 0) for m in markets), default=0)
        if pool.get("withheld_uneconomic_kg", 0) > _EPS:
            r.append({"topic": "economics", "text":
                      f"The planner left this produce out because hauling did not beat the doorstep price "
                      f"(Rs {doorstep:.2f}/kg assumed; best mandi price for {f['crop']} is Rs {best:.2f}/kg, before "
                      f"transport and spoilage)."})
        else:
            r.append({"topic": "economics", "text":
                      f"In the chosen plan this farmer sells at the doorstep (Rs {doorstep:.2f}/kg assumed)."})
        if trips_dropped:
            r.append({"topic": "plan", "text":
                      f"{trips_dropped} trip{'s were' if trips_dropped != 1 else ' was'} dropped from the plan "
                      f"for paying less than the farm gate."})
        if strategy_key and strategy_key.startswith("fallback:"):
            r.append({"topic": "plan", "text": f"No pooled plan beat the baseline '{_label(strategy_key)}'."})
        r.append({"topic": "payout", "text": f"Value to the farmer: {_inr(st['total_inr'])}."})
    return entry


def _input_changes(old, new):
    """Differences between the two plans' INPUTS: what the operator or the world changed between runs."""
    a, b = old["input_snapshot"], new["input_snapshot"]
    out = []
    fa, fb = {v["id"]: v for v in a["fleet"]}, {v["id"]: v for v in b["fleet"]}
    for vid in sorted(set(fa) - set(fb)):
        out.append({"kind": "vehicle_removed", "id": vid, "text": f"Vehicle {vid} ({fa[vid]['type_name']}) is no longer in the fleet."})
    for vid in sorted(set(fb) - set(fa)):
        out.append({"kind": "vehicle_added", "id": vid, "text": f"Vehicle {vid} ({fb[vid]['type_name']}) joined the fleet."})
    ga, gb = {f["id"]: f for f in a["farmers"]}, {f["id"]: f for f in b["farmers"]}
    for fid in sorted(set(ga) - set(gb)):
        out.append({"kind": "farmer_left", "id": fid, "text": f"Farmer {fid} is no longer in the plan."})
    for fid in sorted(set(gb) - set(ga)):
        out.append({"kind": "farmer_joined", "id": fid, "text": f"Farmer {fid} joined the plan."})
    for fid in sorted(set(ga) & set(gb)):
        x, y = ga[fid], gb[fid]
        bits = []
        if abs(x["qty_kg"] - y["qty_kg"]) >= _MOVE_KG:
            bits.append(f"quantity {x['qty_kg']:,.0f} -> {y['qty_kg']:,.0f} kg")
        if bool(x.get("needs_refrigeration")) != bool(y.get("needs_refrigeration")):
            bits.append("refrigeration need " + ("added" if y.get("needs_refrigeration") else "removed"))
        if abs(x["deadline_hr"] - y["deadline_hr"]) >= 0.25:
            bits.append(f"deadline hour {x['deadline_hr']:.1f} -> {y['deadline_hr']:.1f}")
        if abs(x["ready_hr"] - y["ready_hr"]) >= 0.25:
            bits.append(f"ready hour {x['ready_hr']:.1f} -> {y['ready_hr']:.1f}")
        if bits:
            out.append({"kind": "farmer_changed", "id": fid, "text": f"Farmer {fid}: " + ", ".join(bits) + "."})
    ma, mb = {m["id"]: m for m in a["markets"]}, {m["id"]: m for m in b["markets"]}
    moved = sum(1 for mid in set(ma) & set(mb) for c, p in mb[mid]["price"].items()
                if c in ma[mid]["price"] and abs(ma[mid]["price"][c] - p) >= _MOVE_PRICE)
    if moved:
        out.append({"kind": "prices_changed", "id": None, "text": f"{moved} mandi crop prices changed."})
    ta = ((old.get("realistic_baselines") or {}).get("temperature") or {}).get("temp_c")
    tb = ((new.get("realistic_baselines") or {}).get("temperature") or {}).get("temp_c")
    if ta is not None and tb is not None and abs(ta - tb) >= 0.5:
        out.append({"kind": "temperature_changed", "id": None, "text": f"Room temperature moved from {ta:.1f} C to {tb:.1f} C."})
    return out


def _changes(old, new):
    diff = advisor.diff_plans(old, new)
    inputs = _input_changes(old, new)
    removed = {c["id"] for c in inputs if c["kind"] == "vehicle_removed"}
    own = {c["id"] for c in inputs if c["kind"] == "farmer_changed"}
    for c in diff["changed"]:
        prev_v = c["before"].get("vehicle_id")
        if c["farmer_id"] in own:
            c["cause"] = "This farmer's own details changed."
        elif prev_v in removed:
            c["cause"] = f"Their previous vehicle ({prev_v}) left the fleet."
        elif inputs:
            c["cause"] = "The plan was re-optimised after other inputs changed."
        else:
            c["cause"] = "Same inputs; the planner reached a different result."
    n = diff["farmers_changed"]
    text = (f"{n} farmer{'s' if n != 1 else ''} changed since the previous plan; "
            f"{diff['farmers_unchanged']} did not.")
    return {"text": text, "inputs": inputs, **diff}


def explain_plan(plan, old_plan=None, farmer_id=None):
    """See the module docstring. farmer_id limits `farmers` to one entry (KeyError if not in the plan)."""
    snap, ilo = plan["input_snapshot"], plan["integrated_logistics_optimization"]
    pools, farmers = ilo["pools"], snap["farmers"]
    fleet = {v["id"]: v for v in snap["fleet"]}
    meta = (plan.get("realistic_baselines") or {}).get("ilo_meta") or {}
    strategy = _strategy(plan)
    stm = {s["farmer_id"]: s for s in advisor.payout_statements(plan)["statements"]}
    entries = []
    for f in farmers:
        pool = advisor._pool_for(pools, f["id"])
        entries.append(_farmer_entry(f, pool, stm[f["id"]], fleet, snap["markets"], strategy["chosen"],
                                     int(meta.get("trips_dropped_below_farmgate") or 0)))
    counts = {k: sum(1 for e in entries if e["status"] == k) for k in ("hauled", "farmgate", "unserved")}
    needs = [{"pool": i, "farmer_ids": p["farmer_ids"], "kg": p["unserved_no_vehicle_kg"],
              "reason": p.get("no_truck_reason") or "No vehicle could take this pool."}
             for i, p in enumerate(pools)
             if p["vehicle_id"] is None and p.get("unserved_no_vehicle_kg", 0.0) > _EPS and not p.get("withheld")]
    out = {
        "summary": {"farmers": len(farmers), **counts, "strategy": strategy,
                    "text": (f"{counts['hauled']} of {len(farmers)} farmers are hauled, {counts['farmgate']} sell at the "
                             f"farm gate and {counts['unserved']} got no truck. " + (strategy["text"] or "")).strip()},
        "refrigeration": _refrigeration(plan, fleet, farmers, pools),
        "needs_operator": needs,
        "farmers": entries,
        "changes": _changes(old_plan, plan) if old_plan is not None else None,
        "notes": ["Built from the stored plan only: no model was asked to reason about it. Doorstep prices are assumptions."],
    }
    if farmer_id is not None:
        out["farmers"] = [e for e in entries if e["farmer_id"] == farmer_id]
        if not out["farmers"]:
            raise KeyError(farmer_id)
    return out
