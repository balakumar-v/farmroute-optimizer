// Pure helpers for the vehicle cards on the Plan tab: group the plan's pools by the vehicle that hauls them.
// No React here so it can be unit tested.
import type { Farmer, Pool, Vehicle } from "./types";

export interface BoardFarmer {
  id: number;
  crop: string;
  qty: number;
  lat?: number;
  lng?: number;
}

export interface BoardTrip {
  poolIndex: number;
  farmers: BoardFarmer[];
  loadKg: number;
  marketIds: number[];
  revenue: number;
  transport: number;
  net: number;
  spoiledKg: number;
  unsoldKg: number;
}

export interface BoardTruck {
  /** stable key: `v<id>` for an owned vehicle, `hired-<poolIndex>` for a hired one */
  key: string;
  vehicleId: number | null;
  title: string;
  sub: string;
  capacityKg: number | null;
  refrigerated: boolean;
  hired: boolean;
  trips: BoardTrip[];
  farmerCount: number;
  /** fullest single trip as a % of capacity (null when the capacity is unknown) */
  peakLoadPct: number | null;
  net: number;
}

export type NotHauledKind = "farmgate" | "withheld" | "notruck";
export interface BoardNotHauled {
  key: string;
  poolIndex: number;
  kind: NotHauledKind;
  reason?: string;
  farmers: BoardFarmer[];
  qtyKg: number;
}

export interface Board {
  trucks: BoardTruck[];
  notHauled: BoardNotHauled[];
}

const num = (v: number | undefined | null) => (typeof v === "number" && Number.isFinite(v) ? v : 0);

function boardFarmers(ids: number[], byId: Map<number, Farmer>): BoardFarmer[] {
  return ids.map((id) => {
    const f = byId.get(id);
    return f ? { id, crop: f.crop, qty: f.qty_kg, lat: f.lat, lng: f.lng } : { id, crop: "?", qty: 0 };
  });
}

/** Group pools by hauling truck. A truck that makes several trips appears once with all its trips; pools nobody
 *  hauled (farm gate, withheld, no truck) go in `notHauled`. */
export function buildBoard(pools: Pool[], farmers: Farmer[], vehicles: Vehicle[]): Board {
  const farmerById = new Map(farmers.map((f) => [f.id, f] as const));
  const vehicleById = new Map(vehicles.map((v) => [v.id, v] as const));
  const trucks = new Map<string, BoardTruck>();
  const notHauled: BoardNotHauled[] = [];

  pools.forEach((p, poolIndex) => {
    const fs = boardFarmers(p.farmer_ids ?? [], farmerById);
    const sumQty = fs.reduce((a, f) => a + f.qty, 0);
    const loadKg = p.total_qty_kg ?? sumQty;
    const kind: NotHauledKind | null = p.sold_at_farmgate ? "farmgate" : p.withheld ? "withheld" : p.vehicle_id == null ? "notruck" : null;
    if (kind) {
      notHauled.push({ key: `nh-${poolIndex}`, poolIndex, kind, reason: kind === "notruck" ? p.no_truck_reason : undefined, farmers: fs, qtyKg: loadKg });
      return;
    }
    const hired = !!p.spot_hire || (p.vehicle_id as number) < 0;
    const key = hired ? `hired-${poolIndex}` : `v${p.vehicle_id}`;
    const trip: BoardTrip = {
      poolIndex, farmers: fs, loadKg, marketIds: p.markets_used ?? [],
      revenue: num(p.revenue), transport: num(p.transport_cost), net: num(p.net_return),
      spoiledKg: num(p.spoilage_loss_kg), unsoldKg: num(p.unsold_kg),
    };
    let t = trucks.get(key);
    if (!t) {
      const v = hired ? undefined : vehicleById.get(p.vehicle_id as number);
      const spec = p.vehicle_spec;
      // a hired vehicle that makes several loads for one big lot (spec.loads) carries capacity x loads in total
      const cap = v?.capacity_kg ?? (spec?.capacity_kg != null ? spec.capacity_kg * (spec.loads && spec.loads > 1 ? spec.loads : 1) : null);
      const refrigerated = v?.refrigerated ?? spec?.refrigerated ?? false;
      t = {
        key, vehicleId: hired ? null : (p.vehicle_id as number),
        title: hired ? `Hired truck (pool ${poolIndex + 1})` : `Vehicle ${p.vehicle_id}`,
        sub: [v?.type_name ?? spec?.type_name, cap != null ? `${Math.round(cap)} kg` : null].filter(Boolean).join(" · "),
        capacityKg: cap, refrigerated, hired, trips: [], farmerCount: 0, peakLoadPct: null, net: 0,
      };
      trucks.set(key, t);
    }
    t.trips.push(trip);
    t.farmerCount += fs.length;
    t.net += trip.net;
  });

  const list = [...trucks.values()];
  list.sort((a, b) => (a.hired === b.hired ? (a.vehicleId ?? a.trips[0].poolIndex) - (b.vehicleId ?? b.trips[0].poolIndex) : a.hired ? 1 : -1));
  list.forEach((t) => {
    if (t.capacityKg && t.capacityKg > 0) t.peakLoadPct = (Math.max(...t.trips.map((x) => x.loadKg)) / t.capacityKg) * 100;
  });
  return { trucks: list, notHauled };
}

/** Card key for a not-hauled pool: farm-gate and withheld pools are merged per kind (there can be dozens of
 *  one-farmer pools), while each no-truck pool keeps its own card because it carries its own reason. */
export function notHauledKey(n: BoardNotHauled): string {
  return n.kind === "notruck" ? n.key : `nhg-${n.kind}`;
}

export interface NotHauledGroup {
  key: string;
  kind: NotHauledKind;
  reason?: string;
  poolNumbers: number[];
  farmers: BoardFarmer[];
  qtyKg: number;
}

export function groupNotHauled(items: BoardNotHauled[]): NotHauledGroup[] {
  const groups = new Map<string, NotHauledGroup>();
  for (const n of items) {
    const key = notHauledKey(n);
    let g = groups.get(key);
    if (!g) { g = { key, kind: n.kind, reason: n.reason, poolNumbers: [], farmers: [], qtyKg: 0 }; groups.set(key, g); }
    g.poolNumbers.push(n.poolIndex + 1);
    g.farmers.push(...n.farmers);
    g.qtyKg += n.qtyKg;
  }
  return [...groups.values()];
}
