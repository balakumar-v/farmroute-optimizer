import { describe, expect, it } from "vitest";
import { buildBoard, groupNotHauled } from "./poolBoard";
import type { Farmer, Pool, Vehicle } from "./types";

const F = (id: number, crop = "tomato", qty = 100, lat = 25 + id * 0.01, lng = 84 + id * 0.01): Farmer =>
  ({ id, crop, qty_kg: qty, lat, lng, ready_hr: 6, deadline_hr: 20, needs_refrigeration: false });
const V = (id: number, cap = 1000, refrigerated = false): Vehicle =>
  ({ id, type_name: "Mini truck", capacity_kg: cap, refrigerated, fixed_cost: 0, per_km_cost: 0 });

const farmers = [F(0), F(1), F(2), F(3), F(4), F(5)];
const vehicles = [V(0), V(1, 2000, true)];

describe("buildBoard", () => {
  it("groups pools by truck, and a truck with two trips appears once", () => {
    const pools: Pool[] = [
      { farmer_ids: [0, 1], vehicle_id: 1, total_qty_kg: 200, net_return: 50, markets_used: [0] },
      { farmer_ids: [2], vehicle_id: 0, total_qty_kg: 100, net_return: 20 },
      { farmer_ids: [3], vehicle_id: 1, total_qty_kg: 100, net_return: 30 },
    ];
    const b = buildBoard(pools, farmers, vehicles);
    expect(b.trucks.map((t) => t.key)).toEqual(["v0", "v1"]);
    const v1 = b.trucks[1];
    expect(v1.trips.map((t) => t.poolIndex)).toEqual([0, 2]);
    expect(v1.farmerCount).toBe(3);
    expect(v1.net).toBe(80);
    expect(v1.capacityKg).toBe(2000);
    expect(v1.refrigerated).toBe(true);
    expect(v1.peakLoadPct).toBeCloseTo(10);
  });

  it("puts farm-gate, withheld and no-truck pools in notHauled with their reason", () => {
    const pools: Pool[] = [
      { farmer_ids: [0], sold_at_farmgate: true, vehicle_id: null, total_qty_kg: 100 },
      { farmer_ids: [1], withheld: true, vehicle_id: null },
      { farmer_ids: [2], vehicle_id: null, no_truck_reason: "no refrigerated truck", total_qty_kg: 100 },
      { farmer_ids: [3], vehicle_id: 0, total_qty_kg: 100 },
    ];
    const b = buildBoard(pools, farmers, vehicles);
    expect(b.trucks).toHaveLength(1);
    expect(b.notHauled.map((n) => n.kind)).toEqual(["farmgate", "withheld", "notruck"]);
    expect(b.notHauled[2].reason).toBe("no refrigerated truck");
    expect(b.notHauled[0].qtyKg).toBe(100);
  });

  it("keeps each hired truck separate, after the owned fleet, using vehicle_spec", () => {
    const pools: Pool[] = [
      { farmer_ids: [0], vehicle_id: -1, spot_hire: true, vehicle_spec: { capacity_kg: 500, refrigerated: true }, total_qty_kg: 100 },
      { farmer_ids: [1], vehicle_id: 0, total_qty_kg: 100 },
      { farmer_ids: [2], vehicle_id: -2, spot_hire: true, vehicle_spec: { capacity_kg: 500 }, total_qty_kg: 100 },
    ];
    const b = buildBoard(pools, farmers, vehicles);
    expect(b.trucks.map((t) => t.key)).toEqual(["v0", "hired-0", "hired-2"]);
    expect(b.trucks[1].hired).toBe(true);
    expect(b.trucks[1].capacityKg).toBe(500);
    expect(b.trucks[1].refrigerated).toBe(true);
    expect(b.trucks[1].vehicleId).toBeNull();
    expect(b.trucks[1].title).toBe("Hired truck (pool 1)");
    expect(b.trucks[1].sub).toBe("500 kg");
  });

  it("counts a multi-load hired vehicle as capacity x loads", () => {
    const b = buildBoard([{ farmer_ids: [0], vehicle_id: -1, spot_hire: true, vehicle_spec: { capacity_kg: 500, loads: 2 }, total_qty_kg: 900 }], farmers, vehicles);
    expect(b.trucks[0].capacityKg).toBe(1000);
    expect(b.trucks[0].peakLoadPct).toBeCloseTo(90);
  });

  it("falls back to summed farmer quantity when total_qty_kg is missing, and tolerates unknown farmers", () => {
    const pools: Pool[] = [{ farmer_ids: [0, 99], vehicle_id: 0 }];
    const b = buildBoard(pools, farmers, vehicles);
    expect(b.trucks[0].trips[0].loadKg).toBe(100);
    expect(b.trucks[0].trips[0].farmers[1]).toEqual({ id: 99, crop: "?", qty: 0 });
  });

  it("handles an empty plan", () => {
    expect(buildBoard([], farmers, vehicles)).toEqual({ trucks: [], notHauled: [] });
  });
});

describe("groupNotHauled", () => {
  it("merges farm-gate and withheld pools per kind but keeps each no-truck pool separate", () => {
    const b = buildBoard([
      { farmer_ids: [0], sold_at_farmgate: true, vehicle_id: null, total_qty_kg: 100 },
      { farmer_ids: [1], sold_at_farmgate: true, vehicle_id: null, total_qty_kg: 50 },
      { farmer_ids: [2], vehicle_id: null, no_truck_reason: "all busy", total_qty_kg: 10 },
      { farmer_ids: [3], vehicle_id: null, no_truck_reason: "too big", total_qty_kg: 20 },
      { farmer_ids: [4], withheld: true, vehicle_id: null, total_qty_kg: 5 },
    ], farmers, vehicles);
    const g = groupNotHauled(b.notHauled);
    expect(g.map((x) => x.key)).toEqual(["nhg-farmgate", "nh-2", "nh-3", "nhg-withheld"]);
    expect(g[0].farmers.map((f) => f.id)).toEqual([0, 1]);
    expect(g[0].poolNumbers).toEqual([1, 2]);
    expect(g[0].qtyKg).toBe(150);
    expect(g[1].reason).toBe("all busy");
  });
});
