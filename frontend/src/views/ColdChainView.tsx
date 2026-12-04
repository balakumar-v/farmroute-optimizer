import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../components/Icon";
import { PageHead } from "../components/Shell";
import type { ColdIncident, ColdLimit, ColdOverview } from "../lib/api";
import { ageText, farmerList, KIND_LABEL, needsDecision, REJECT_LABEL, sparkPoints, STATUS_COLOR, STATUS_LABEL } from "../lib/coldchain";
import { whenText } from "../lib/changeRequests";
import { useApp } from "../state/store";

const OPERATOR_KEY = "farmroute.operatorName";
const REFRESH_MS = 15000;

function Spark({ series, limit }: { series: { t: number; temp_c: number }[]; limit: number }) {
  const p = sparkPoints(series, limit, 140, 36);
  if (!p) return <span className="hint">too few readings to draw</span>;
  return (
    <svg width="140" height="36" role="img" aria-label="Recent temperature readings against the limit" style={{ overflow: "visible" }}>
      <line x1="0" x2="140" y1={p.limitY} y2={p.limitY} stroke="#b00020" strokeDasharray="4 3" strokeWidth="1" />
      <polyline points={p.line} fill="none" stroke="currentColor" strokeWidth="2" />
    </svg>
  );
}

/** Which vehicles' produce is staying cold enough, and what to do when it is not. A rule-based check of each vehicle's own sensor
 *  against limits you can edit (not a trained model); nothing here changes a plan, it records what a person decided. */
export function ColdChainView() {
  const { actions } = useApp();
  const api = actions.api;
  const [ov, setOv] = useState<ColdOverview | null>(null);
  const [list, setList] = useState<ColdIncident[]>([]);
  const [reasons, setReasons] = useState<string[]>([]);
  const [filter, setFilter] = useState("active");
  const [limits, setLimits] = useState<Record<string, ColdLimit> | null>(null);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [operator, setOperator] = useState(() => localStorage.getItem(OPERATOR_KEY) ?? "");
  const [drafts, setDrafts] = useState<Record<number, { accepted?: Set<string>; note: string; reason: string }>>({});
  const [open, setOpen] = useState<ColdIncident | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const typing = useRef(false);

  const load = useCallback(async () => {
    try {
      setOv(await api.coldOverview());
      const r = await api.coldIncidents(filter);
      setList(r.incidents); setReasons(r.reject_reasons);
      setMsg("");
    } catch (e) {
      setOv(null);
      setMsg(e instanceof Error ? e.message : String(e));
    }
  }, [api, filter]);
  useEffect(() => { void load(); const t = setInterval(() => { if (!typing.current) void load(); }, REFRESH_MS); return () => clearInterval(t); }, [load]);
  const loadLimits = async () => setLimits((await api.coldLimits()).limits);

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name); setErr("");
    try { await fn(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(""); }
  };
  const draft = (i: ColdIncident) => drafts[i.id] ?? { note: "", reason: "false_alarm" };
  const setDraft = (i: ColdIncident, d: Partial<{ accepted: Set<string>; note: string; reason: string }>) => setDrafts((all) => ({ ...all, [i.id]: { ...draft(i), ...d } }));
  const accepted = (i: ColdIncident) => draft(i).accepted ?? new Set(i.details.recommendations.map((r) => r.id));

  const decide = (i: ColdIncident, decision: "approve" | "reject" | "escalate") => run(`${decision}${i.id}`, async () => {
    const name = operator.trim();
    if (!name) throw new Error("Enter your name first: the decision is recorded in it.");
    localStorage.setItem(OPERATOR_KEY, name);
    const d = draft(i);
    if (decision === "escalate" && !d.note.trim()) throw new Error("Say to whom you are escalating and why, in the note.");
    await api.coldDecide(i.id, { decision, operator: name, note: d.note.trim(), reason_code: decision === "reject" ? d.reason : undefined,
      accepted: decision === "approve" ? [...accepted(i)] : undefined });
    actions.toast("ok", `Incident ${i.id}: ${decision === "approve" ? "approved" : decision === "reject" ? "rejected" : "escalated"}.`);
    await load();
  });
  const aiSummary = (i: ColdIncident) => run(`ai${i.id}`, async () => {
    const name = operator.trim();
    if (!name) throw new Error("Enter your name first.");
    await api.coldSummary(i.id, name);
    await load();
  });
  const saveLimit = (crop: string) => run(`lim${crop}`, async () => {
    const v = parseFloat((edit[crop] ?? "").replace(",", "."));
    if (!isFinite(v)) throw new Error("Enter a temperature in degrees C.");
    await api.coldSetLimit(crop, v); setEdit((e) => { const n = { ...e }; delete n[crop]; return n; }); await loadLimits(); await load();
  });
  const resetLimit = (crop: string) => run(`lim${crop}`, async () => { await api.coldResetLimit(crop); await loadLimits(); await load(); });

  const act = needsDecision(list);
  const history = list.filter((i) => i.status !== "open" && i.status !== "escalated");

  return (
    <>
      <PageHead title="Cold chain" lede="Is the produce on each vehicle staying cold enough? Each vehicle's own sensor is checked against a limit for the most sensitive crop on board. A sensor that goes quiet is shown as unknown, never as fine. Nothing changes until you decide." />
      <div className="sec">
        {msg && <div className="note warn" role="status"><Icon name="alert" small={false} /><span>{msg}</span></div>}
        {err && <div className="note warn" role="alert"><Icon name="alert" small={false} /><span>{err}</span></div>}
        <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end" }}>
          <label>Your name<input value={operator} maxLength={60} onChange={(e) => setOperator(e.target.value)} placeholder="recorded with each decision" /></label>
          <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void load()}>Check now</button>
        </div>
        <p className="hint">This is a rule-based check on limits you can edit, not a trained prediction. It looks again every {REFRESH_MS / 1000} seconds while this page is open{ov ? ` (plan ${ov.plan_id})` : ""}. If nobody keeps it open, ask your administrator to call <code>POST /coldchain/scan</code> every minute, or a silent sensor will not be noticed.</p>

        <div className="sec-head"><h2>Needs your decision{act.length ? ` (${act.length})` : ""}</h2><span className="grow" /></div>
        {act.length === 0 && ov && <p className="hint">No vehicle needs a decision right now.</p>}
        {act.map((i) => {
          const d = i.details, dr = draft(i);
          return (
            <div key={i.id} className="note" role="group" aria-label={`Incident ${i.id}`} style={{ display: "block", marginBottom: 14, borderLeft: `6px solid ${i.severity === "critical" ? "#b00020" : "#8a5a00"}` }}>
              <strong style={{ color: i.severity === "critical" ? "#b00020" : "#8a5a00" }}>{i.severity.toUpperCase()}</strong>{" "}
              <strong>{KIND_LABEL[i.kind]}</strong> · vehicle {i.vehicle_id} ({d.vehicle.refrigerated ? "refrigerated" : "not refrigerated"} {d.vehicle.type}) · opened {whenText(i.opened_at)}
              {i.status === "escalated" && <> · <strong>escalated by {i.decided_by}</strong>{i.decision_note ? `: ${i.decision_note}` : ""}</>}
              <p style={{ margin: "8px 0" }}>{d.explanation}</p>
              {d.back_in_limit && <p className="hint">The reading is back within the limit ({d.back_in_limit.temp_c} C), but a person still needs to decide.</p>}
              <div className="head-actions" style={{ flexWrap: "wrap", gap: 16, alignItems: "center" }}>
                <Spark series={d.series} limit={d.limit_c} />
                <span className="hint">Limit {d.limit_c} C ({d.limit_crop}) · latest {d.latest.temp_c ?? "?"} C, {ageText(d.latest.age_s)}</span>
              </div>
              <p className="hint" style={{ marginTop: 8 }}>
                <strong>Affected:</strong> {i.farmer_ids.length} farmer{i.farmer_ids.length === 1 ? "" : "s"} ({farmerList(i.farmer_ids)}), {Math.round(d.load.kg).toLocaleString()} kg of {d.load.crops.join(", ")}.
              </p>
              <p style={{ margin: "8px 0 4px" }}><strong>Recommended</strong> (tick what you accept):</p>
              <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {d.recommendations.map((r) => (
                  <li key={r.id}><label style={{ flexDirection: "row", gap: 8, alignItems: "flex-start", fontWeight: 400 }}>
                    <input type="checkbox" checked={accepted(i).has(r.id)} style={{ width: 18, minHeight: 18, marginTop: 3 }}
                      onChange={(e) => { const s = new Set(accepted(i)); if (e.target.checked) s.add(r.id); else s.delete(r.id); setDraft(i, { accepted: s }); }} />
                    <span>{r.text}</span></label></li>
                ))}
              </ul>
              <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end", marginTop: 10 }}>
                <label style={{ flex: 1, minWidth: 220 }}>Note (needed to escalate)<input value={dr.note} maxLength={500}
                  onFocus={() => { typing.current = true; }} onBlur={() => { typing.current = false; }}
                  onChange={(e) => setDraft(i, { note: e.target.value })} placeholder="e.g. asked Ravi to phone the driver" /></label>
                <label>If rejecting<select value={dr.reason} onChange={(e) => setDraft(i, { reason: e.target.value })}>
                  {reasons.map((r) => <option key={r} value={r}>{REJECT_LABEL[r] ?? r}</option>)}</select></label>
              </div>
              <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, marginTop: 8 }}>
                <button className="btn btn-primary" type="button" disabled={busy !== ""} onClick={() => void decide(i, "approve")}>Approve selected</button>
                {i.status === "open" && <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void decide(i, "escalate")}>Escalate</button>}
                <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void decide(i, "reject")}>Reject</button>
                {!d.ai_summary && <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void aiSummary(i)}>{busy === `ai${i.id}` ? "Writing…" : "Add AI summary"}</button>}
              </div>
              {d.ai_summary && <p className="hint" style={{ marginTop: 8 }}><strong>AI summary</strong> (written from the numbers above; check it against them): {d.ai_summary}</p>}
            </div>
          );
        })}

        <div className="sec-head"><h2>Vehicles watched</h2><span className="grow" /></div>
        {ov && (
          <>
            <p className="hint">
              {ov.watched} vehicle{ov.watched === 1 ? "" : "s"} carry produce in plan {ov.plan_id}.
              {ov.hired_trips_unwatched > 0 && ` ${ov.hired_trips_unwatched} hired truck trip${ov.hired_trips_unwatched === 1 ? " has" : "s have"} no sensor id and cannot be watched.`}
              {" "}A sensor posts with the id <code>{ov.plan_id}:&lt;vehicle&gt;</code>.
            </p>
            <div className="tablewrap"><table className="data">
              <thead><tr><th>Vehicle</th><th>Carries</th><th>Limit</th><th>Latest</th><th>Status</th></tr></thead>
              <tbody>{ov.vehicles.map((v) => (
                <tr key={v.vehicle_id}>
                  <td>{v.vehicle_id}<div className="hint">{v.refrigerated ? "refrigerated " : ""}{v.type}</div></td>
                  <td>{Math.round(v.kg).toLocaleString()} kg<div className="hint">{v.crops.join(", ")} · {v.farmers} farmer{v.farmers === 1 ? "" : "s"}</div></td>
                  <td>{v.limit_c} C<div className="hint">{v.limit_crop}</div></td>
                  <td>{v.latest?.temp_c != null ? `${v.latest.temp_c} C` : "none"}<div className="hint">{v.latest ? ageText(v.latest.age_s) : "never reported"}</div></td>
                  <td style={{ color: STATUS_COLOR[v.status], fontWeight: 600 }}>{STATUS_LABEL[v.status]}</td>
                </tr>))}
              </tbody></table></div>
          </>
        )}

        <div className="sec-head"><h2>History</h2><span className="grow" /></div>
        <div className="head-actions" style={{ gap: 8, alignItems: "flex-end" }}>
          <label>Show<select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="active">Waiting for a decision</option><option value="approved">Approved</option><option value="rejected">Rejected</option>
            <option value="resolved">Closed by the system</option><option value="all">All</option></select></label>
        </div>
        {filter !== "active" && history.length === 0 && <p className="hint">Nothing here.</p>}
        {filter !== "active" && history.length > 0 && (
          <div className="tablewrap"><table className="data">
            <thead><tr><th>#</th><th>Vehicle</th><th>What</th><th>Outcome</th><th /></tr></thead>
            <tbody>{history.map((i) => (
              <tr key={i.id}><td>{i.id}</td><td>{i.vehicle_id}</td><td>{KIND_LABEL[i.kind]}<div className="hint">{whenText(i.opened_at)}</div></td>
                <td>{i.status}{i.decided_by ? ` by ${i.decided_by}` : ""}{i.reason_code ? ` (${REJECT_LABEL[i.reason_code] ?? i.reason_code})` : ""}{i.decision_note && <div className="hint">{i.decision_note}</div>}</td>
                <td><button className="btn btn-secondary" type="button" onClick={() => void run(`h${i.id}`, async () => setOpen(await api.coldIncident(i.id)))}>History</button></td></tr>))}
            </tbody></table></div>
        )}
        {open && (
          <div className="note" role="dialog" aria-label={`History of incident ${open.id}`} style={{ display: "block", marginTop: 12 }}>
            <strong>Incident {open.id} history</strong>
            <ul>{(open.events ?? []).map((e, k) => <li key={k}>{whenText(e.at)} · <strong>{e.actor}</strong> · {e.action}{e.note ? `: ${e.note}` : ""}</li>)}
</ul>
            <button className="btn btn-secondary" type="button" onClick={() => setOpen(null)}>Close</button>
          </div>
        )}

        <details className="pb-more" onToggle={(e) => { if ((e.target as HTMLDetailsElement).open && !limits) void loadLimits(); }}>
          <summary>Safe-temperature limits</summary>
          <p className="hint">Starting values come from general post-harvest guidance and are not a standard for your produce or route. Set what your FPO or buyers require. A vehicle uses the strictest limit of the crops on board.</p>
          {limits && <div className="tablewrap"><table className="data"><thead><tr><th>Crop</th><th>Limit (C)</th><th /></tr></thead>
            <tbody>{Object.entries(limits).map(([crop, l]) => (
              <tr key={crop}><td>{crop}{l.custom && <div className="hint">default {l.default_c}</div>}</td>
                <td><input style={{ width: 80 }} value={edit[crop] ?? String(l.max_c)} onChange={(e) => setEdit((x) => ({ ...x, [crop]: e.target.value }))} /></td>
                <td><button className="btn btn-secondary" type="button" disabled={busy !== "" || edit[crop] === undefined} onClick={() => void saveLimit(crop)}>Save</button>{" "}
                  {l.custom && <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void resetLimit(crop)}>Use default</button>}</td></tr>))}
            </tbody></table></div>}
        </details>
      </div>
    </>
  );
}
