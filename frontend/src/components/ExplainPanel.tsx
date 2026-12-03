import { useEffect, useState } from "react";
import type { PlanExplanation } from "../lib/api";
import { useApp } from "../state/store";

/** Why the plan looks the way it does. Every line comes from the stored plan (no model-written reasoning). */
export function ExplainPanel({ planId }: { planId: number }) {
  const { actions } = useApp();
  const api = actions.api;
  const [x, setX] = useState<PlanExplanation | null>(null);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    setX(null); setErr(""); setOpen(null);
    api.explain(planId).then((r) => { if (live) setX(r); }).catch((e) => { if (live) setErr(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [api, planId]);
  if (err) return <div className="note warn" role="note"><span>Explanation unavailable: {err}</span></div>;
  if (!x) return null;
  const ch = x.changes;
  return (
    <div className="sec">
      <div className="sec-head"><h2>Why this plan</h2><span className="grow" /></div>
      <div className="note" role="note"><span>{x.summary.text}</span></div>
      <div className="note" role="note"><span>{x.refrigeration.text}</span></div>
      {x.needs_operator.length > 0 && (
        <div className="note warn" role="note"><span>
          Needs your decision: {x.needs_operator.map((n) => `${n.farmer_ids.length} farmer${n.farmer_ids.length === 1 ? "" : "s"} (${Math.round(n.kg)} kg) - ${n.reason}`).join("; ")}.
        </span></div>
      )}
      {ch && (
        <details className="pb-more">
          <summary>Since plan #{x.compared_with_plan_id}: {ch.text}</summary>
          {ch.inputs.length > 0 && <ul>{ch.inputs.map((c, i) => <li key={i}>{c.text}</li>)}</ul>}
          <ul>{ch.changed.slice(0, 20).map((c) => <li key={c.farmer_id}>Farmer {c.farmer_id}: {c.why.join("; ")}. {c.cause}</li>)}</ul>
          {ch.changed.length > 20 && <p>and {ch.changed.length - 20} more.</p>}
        </details>
      )}
      <details className="pb-more">
        <summary>Reason for every farmer</summary>
        <div className="tablewrap">
          <table>
            <thead><tr><th>Farmer</th><th>Crop</th><th>Outcome</th><th /></tr></thead>
            <tbody>
              {x.farmers.map((f) => (
                <tr key={f.farmer_id}>
                  <td>{f.farmer_id}</td><td>{f.crop}</td>
                  <td>
                    {f.headline}
                    {open === f.farmer_id && <ul>{f.reasons.map((r, i) => <li key={i}>{r.text}</li>)}</ul>}
                  </td>
                  <td><button className="btn btn-secondary" type="button" onClick={() => setOpen(open === f.farmer_id ? null : f.farmer_id)}>{open === f.farmer_id ? "Hide" : "Why?"}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p className="sensor-strip">{x.notes[0]}</p>
    </div>
  );
}
