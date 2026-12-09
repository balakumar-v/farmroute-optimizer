import { useMemo, useRef, useState } from "react";
import { buildBoard, groupNotHauled, type BoardTruck } from "../lib/poolBoard";
import { fmt, inr } from "../lib/format";
import type { Pool } from "../lib/types";
import { useApp } from "../state/store";
import { usePlanExplanation, whyNotHauled } from "../lib/usePlanExplanation";
import { groupByReason } from "../lib/reasons";

const NH_LABEL = { farmgate: "Sold at the farm gate", withheld: "Withheld: unprofitable", notruck: "Got no truck" } as const;
/** Shown for every group straight away, and replaced by each farmer's own reason once the plan's explanation loads. */
const NH_WHY = {
  farmgate: "Hauling would not pay these farmers more than selling at the doorstep, so the plan leaves their produce at the farm gate.",
  withheld: "The trip would have lost money, so the plan did not send it.",
  notruck: "No vehicle could take this load. The plan does not invent one: add a suitable vehicle or contact the farmer.",
} as const;

function VehicleCard({ t, selected, onSelect }: { t: BoardTruck; selected: boolean; onSelect: (k: string) => void }) {
  const pct = t.peakLoadPct;
  const over = pct != null && pct > 100.5;
  return (
    <button type="button" className={"vc" + (t.hired ? " hired" : t.refrigerated ? " cold" : "")} aria-pressed={selected} aria-controls="vc-detail"
      onClick={() => onSelect(t.key)}>
      <span className="vc-top">
        <span className="vc-name">{t.title}</span>
        {t.hired && <span className="tag warn">Hired</span>}
        {t.refrigerated && <span className="tag cold">Refrigerated</span>}
        {over && <span className="tag bad" title="This plan loads more than the vehicle's stated capacity">Over capacity</span>}
      </span>
      {t.sub && <span className="vc-type">{t.sub}</span>}
      <span className="vc-big"><b>{t.farmerCount}</b>farmer{t.farmerCount === 1 ? "" : "s"} pooled</span>
      {pct != null && t.capacityKg != null && (
        <span className="vc-load">
          <span className="vc-load-top"><span>{t.trips.length > 1 ? "Fullest trip" : "Load"}</span><span>{fmt(pct, 0)}% of {fmt(t.capacityKg, 0)} kg</span></span>
          <span className={"vc-bar" + (over ? " over" : "")} role="img" aria-label={`${fmt(pct, 0)}% of capacity`}><i style={{ width: `${Math.min(100, pct)}%` }} /></span>
        </span>
      )}
      <span className="vc-foot"><span>{t.trips.length} trip{t.trips.length === 1 ? "" : "s"} · net <b>{inr(t.net)}</b></span><span className="vc-cta">{selected ? "Hide farmers" : "Show farmers"}</span></span>
    </button>
  );
}

function VehicleDetail({ t, onClose }: { t: BoardTruck; onClose: () => void }) {
  return (
    <section className="vd" id="vc-detail" aria-live="polite" aria-label={`Farmers pooled on ${t.title}`}>
      <div className="vd-head">
        <h3>{t.title}: who is pooled on it</h3>
        <span className="pb-muted">{t.farmerCount} farmer{t.farmerCount === 1 ? "" : "s"} · {t.trips.length} trip{t.trips.length === 1 ? "" : "s"}</span>
        <span className="grow" />
        <button type="button" className="btn btn-secondary" onClick={onClose}>Close</button>
      </div>
      {t.trips.map((trip, i) => (
        <div className="vd-trip" key={trip.poolIndex}>
          <h4>{t.trips.length > 1 ? `Trip ${i + 1}` : "Load"} <span>(pool {trip.poolIndex + 1})</span></h4>
          <div className="tablewrap">
            <table className="data">
              <thead><tr><th>Farmer</th><th>Produce</th><th className="num">Quantity</th></tr></thead>
              <tbody>
                {trip.farmers.map((f) => (
                  <tr key={f.id}><td>Farmer {f.id}</td><td className="crop">{f.crop}</td><td className="num">{fmt(f.qty, 0)} kg</td></tr>
                ))}
              </tbody>
              <tfoot><tr><td>Total</td><td /><td className="num">{fmt(trip.loadKg, 0)} kg</td></tr></tfoot>
            </table>
          </div>
          <p className="vd-foot">
            <span>Sells at</span>
            {trip.marketIds.length ? trip.marketIds.map((m) => <span key={m} className="tag">Market {m}</span>) : <span className="pb-muted">no market</span>}
            <span>· net <b>{inr(trip.net)}</b></span>
            {trip.spoiledKg > 0.05 && <span>· {fmt(trip.spoiledKg, 1)} kg spoiled</span>}
            {trip.unsoldKg > 0.05 && <span>· {fmt(trip.unsoldKg, 1)} kg unsold</span>}
          </p>
        </div>
      ))}
    </section>
  );
}

/** The vehicles a plan uses, as large cards. Click one to see every farmer pooled on it and what they bring. */
export function PoolBoard({ pools, planId }: { pools: Pool[]; planId?: number }) {
  const { state } = useApp();
  const { data: explained } = usePlanExplanation(planId ?? -1);
  const why = useMemo(() => new Map((explained?.farmers ?? []).map((f) => [f.farmer_id, whyNotHauled(f)] as const)), [explained]);
  const board = useMemo(() => buildBoard(pools, state.farmers, state.vehicles), [pools, state.farmers, state.vehicles]);
  const groups = useMemo(() => groupNotHauled(board.notHauled), [board]);
  const [sel, setSel] = useState<string | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  if (!pools.length) return <p className="hint">No pools in this plan.</p>;

  const select = (k: string) => {
    const next = sel === k ? null : k;
    setSel(next);
    if (next) requestAnimationFrame(() => detailRef.current?.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));
  };
  const chosen = board.trucks.find((t) => t.key === sel) ?? null;
  const hauled = board.trucks.reduce((a, t) => a + t.farmerCount, 0);
  const left = groups.reduce((a, g) => a + g.farmers.length, 0);

  return (
    <div className="pb">
      <p className="vc-intro">
        <b>{board.trucks.length}</b> vehicle{board.trucks.length === 1 ? "" : "s"} used, carrying <b>{hauled}</b> farmer{hauled === 1 ? "" : "s"}.
        {board.trucks.length > 0 && " Click a vehicle to see who is pooled onto it and what they bring."}
      </p>
      <div className="vc-grid">
        {board.trucks.map((t) => <VehicleCard key={t.key} t={t} selected={sel === t.key} onSelect={select} />)}
      </div>
      <div ref={detailRef}>{chosen && <VehicleDetail t={chosen} onClose={() => setSel(null)} />}</div>

      {groups.length > 0 && (
        <details className="nh-box">
          <summary>Not hauled by any vehicle: {left} farmer{left === 1 ? "" : "s"}</summary>
          {groups.map((g) => (
            <div className="nh-group" key={g.key}>
              <h4><span className={"tag " + (g.kind === "notruck" ? "bad" : "warn")}>{NH_LABEL[g.kind]}</span><span className="pb-muted">{g.poolNumbers.length === 1 ? `pool ${g.poolNumbers[0]}` : `${g.poolNumbers.length} pools`} · {fmt(g.qtyKg, 0)} kg</span></h4>
              <p>{g.reason || NH_WHY[g.kind]}</p>
              <ul className="nh-why">{groupByReason(g.farmers.map((f) => ({ ...f, why: why.get(f.id) }))).map((r) => (
                <li key={r.why + r.ids}><b>{r.ids}</b> <span className="pb-muted">{r.crops} · {fmt(r.kg, 0)} kg</span>
                  {r.why && r.why !== g.reason && <span className="nh-reason">{r.why}</span>}</li>
              ))}</ul>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
