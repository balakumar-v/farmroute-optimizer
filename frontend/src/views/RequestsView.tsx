import { useCallback, useEffect, useMemo, useState } from "react";
import { AssistPanel } from "../components/AssistPanel";
import { BusyButton, PageHead } from "../components/Shell";
import { Icon } from "../components/Icon";
import type { ChangeList, ChangePreview, ChangeReason, ChangeStatus } from "../lib/api";
import { clashingPairs, lineText, previewRows, rawText, reasonLabel, REASONS, rupees, sameIds, STATUS_FILTERS, whenText } from "../lib/changeRequests";
import { useApp } from "../state/store";


function OfflineConflictQueue({ apiBase }: { apiBase: string }) {
  const [items, setItems] = useState<Array<{ id: number; farmer_id: number; submitted_at: number; reason: string; structured: unknown }>>([]);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try {
      const headers = new Headers();
      const token = localStorage.getItem("farmroute.adminToken");
      if (token) headers.set("Authorization", `Bearer ${token}`);
      const response = await fetch(`${apiBase}/offline-request-conflicts`, { headers });
      if (!response.ok) throw new Error(response.status === 401 ? "Admin authentication is required." : `Could not load offline conflicts (${response.status}).`);
      const data = await response.json(); setItems(data.conflicts || []); setError("");
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  }, [apiBase]);
  useEffect(() => { void load(); }, [load]);
  const markReviewed = async (id: number) => {
    const headers = new Headers({ "Content-Type": "application/json" });
    const token = localStorage.getItem("farmroute.adminToken");
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(`${apiBase}/offline-request-conflicts/${id}/reviewed`, { method: "POST", headers });
    if (!response.ok) { setError(`Could not mark conflict ${id} as reviewed.`); return; }
    await load();
  };
  return <section className="sec" style={{ marginTop: 18 }}>
    <div className="sec-head"><h2>Offline requests needing review</h2><button className="btn btn-secondary" type="button" onClick={() => void load()}>Refresh</button></div>
    <p className="hint">These offline submissions could not be reconciled safely. Review the reason and submitted structured details with the farmer before creating a replacement request.</p>
    {error && <div className="note warn" role="alert">{error}</div>}
    {!error && items.length === 0 && <p className="hint">No offline conflicts are waiting for review.</p>}
    {items.map((item) => <article className="note warn" key={item.id} style={{ display: "block", marginTop: 10 }}>
      <strong>Farmer {item.farmer_id} · Conflict #{item.id}</strong>
      <p>{item.reason}</p>
      <p className="hint">Submitted: {new Date(item.submitted_at * 1000).toLocaleString()}</p>
      <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(item.structured, null, 2)}</pre>
      <button className="btn btn-secondary" type="button" onClick={() => void markReviewed(item.id)}>Mark reviewed</button>
    </article>)}
  </section>;
}

/** Farmers ask (in the farmer app) for a different quantity or time, or to leave the plan; nothing changes until you approve here. */
export function RequestsView() {
  const { state, actions } = useApp();
  const api = actions.api;
  const [status, setStatus] = useState<ChangeStatus>("pending");
  const [list, setList] = useState<ChangeList | null>(null);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [preview, setPreview] = useState<{ p: ChangePreview; ids: number[] } | null>(null);
  const [reason, setReason] = useState<ChangeReason>("other");
  const [day, setDay] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name); setErr("");
    try { await fn(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(""); }
  };
  const load = useCallback(async () => {
    const l = await api.changeRequests(status);
    setList(l);
    setDay(l.plan_day);
    const here = new Set(l.requests.map((r) => r.id));
    setSel((s) => new Set([...s].filter((id) => here.has(id))));
  }, [api, status]);
  const refresh = () => run("load", load);
  useEffect(() => { setPreview(null); setSel(new Set()); void refresh(); }, [status, state.apiBase]);   // eslint-disable-line react-hooks/exhaustive-deps

  const pending = status === "pending";
  const ids = useMemo(() => [...sel].sort((a, b) => a - b), [sel]);
  const all = list?.requests ?? [];
  const clashes = useMemo(() => clashingPairs(ids, all), [ids, all]);
  // Approve only what was previewed, and only while the published plan is still the one previewed against.
  const fresh = preview !== null && sameIds(preview.ids, ids) && list?.published_plan_id === preview.p.base_plan_id && clashes.length === 0;
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const rows = useMemo(() => (preview ? previewRows(preview.p.diff, preview.p.requested_farmer_ids) : []), [preview]);
  const unasked = rows.filter((r) => !r.asked).length;

  const doPreview = () => run("preview", async () => {
    try { setPreview({ p: await api.previewChanges(ids), ids }); }
    catch (e) { setPreview(null); await load(); throw e; }
  });
  const doApprove = () => {
    if (!preview || !fresh) return;
    const n = ids.length;
    const ask = `Approve ${n} request${n === 1 ? "" : "s"}, recompute and publish the plan?\n\n`
      + `${rows.length} farmer${rows.length === 1 ? "" : "s"} would be affected${unasked ? `, ${unasked} of them did not ask` : ""}. Farmers whose plan changed are messaged.`;
    if (!window.confirm(ask)) return;
    void run("approve", async () => {
      try {
        const r = await api.approveChanges(ids, preview.p.base_plan_id);
        actions.toast("ok", `Approved ${r.approved.length}. Plan ${r.plan_id} is live; ${r.farmers_changed} farmers have a changed plan.`);
        setPreview(null); setSel(new Set());
        await actions.dataChanged();
      } catch (e) { setPreview(null); await load(); throw e; }
      await load();
    });
  };
  const doReject = () => run("reject", async () => {
    for (const id of ids) await api.rejectChange(id, reason);
    actions.toast("ok", `Rejected ${ids.length} request${ids.length === 1 ? "" : "s"}.`);
    setPreview(null); setSel(new Set());
    await load();
  });
  const toggleWindow = () => run("window", async () => { if (list) { await api.changeWindow({ is_open: !list.window_open }); await load(); } });
  const savePlanDay = (value: string | null) => run("planday", async () => { await api.changeWindow({ plan_day: value }); await load(); });

  return (
    <>
      <PageHead title="Farmer requests" lede="Farmers ask for a different quantity or time, to leave the plan, or to join the pooling because their own trader pays less, in the farmer app. Nothing changes until you approve." />
      <div className="sec">
        <p className="hint">
          {list === null ? "Checking…" : list.published_plan_id === null
            ? "No plan is published, so farmers cannot send requests yet."
            : <>Farmers see <strong>plan {list.published_plan_id}</strong>. Requests are <strong>{list.window_open ? "open" : "closed"}</strong>.</>}
        </p>
        {err && <div className="note warn" role="alert"><Icon name="alert" small={false} /><span>{err}</span></div>}
        <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end" }}>
          <label>Show<select value={status} onChange={(e) => setStatus(e.target.value as ChangeStatus)}>
            {STATUS_FILTERS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}</select></label>
          <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void refresh()}>Refresh</button>
          {list && <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={toggleWindow}>
            {list.window_open ? "Close requests (dispatch started)" : "Open requests again"}</button>}
        </div>
        {list && (
          <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end", marginTop: 12 }}>
            <label>Hour 0 of the plan is the date<input type="date" value={day} onChange={(e) => setDay(e.target.value)} /></label>
            <button className="btn btn-secondary" type="button" disabled={busy !== "" || !day || day === list.plan_day} onClick={() => void savePlanDay(day)}>Save date</button>
            <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void savePlanDay(null)}>Use the publish date</button>
          </div>
        )}
        {list && <p className="hint">This is how a farmer's "tomorrow 6 AM" becomes an hour: today is {list.today}, so tomorrow is {Math.round((Date.parse(list.today) - Date.parse(list.plan_day)) / 864e5) + 1} day(s) after hour 0. A time with no day means the plan day.</p>}

        <OfflineConflictQueue apiBase={state.apiBase} />

        <AssistPanel onSent={() => void refresh()} />

        {list && all.length === 0 && <p className="hint">{pending ? "No requests are waiting." : "Nothing here."}</p>}
        {all.length > 0 && (
          <div className="tablewrap" style={{ marginTop: 12 }}>
            <table className="data">
              <thead><tr>{pending && <th><span className="sr-only">Select</span></th>}<th>Farmer</th><th>They wrote</th><th>It means</th><th>Asked</th>{!pending && <th>Result</th>}</tr></thead>
              <tbody>{all.map((r) => (
                <tr key={r.id}>
                  {pending && <td><input type="checkbox" aria-label={`Select request ${r.id}`} checked={sel.has(r.id)} onChange={() => toggle(r.id)} /></td>}
                  <td>{r.farmer_id}{r.crop ? <span className="hint"> · {r.crop}</span> : null}<div className="hint">request #{r.id}</div>
                    {r.submitted_by === "operator" && <div className="hint"><strong>Made by {r.assisted_by} for the farmer</strong>{r.assist_how ? `, agreed ${r.assist_how === "read_back_by_phone" ? "on the phone" : "in person"}` : ""}</div>}
                    {r.overlaps?.length > 0 && <div className="hint" style={{ color: "var(--warn, #8a5a00)" }}>clashes with {r.overlaps.map((o) => `#${o}`).join(", ")}</div>}</td>
                  <td style={{ maxWidth: 260, overflowWrap: "anywhere" }}>{rawText(r)}</td>
                  <td>{r.changes.map((c) => <div key={c.field}>{lineText(c)}</div>)}</td>
                  <td>{whenText(r.created_at)}</td>
                  {!pending && <td>{r.status === "rejected" ? `Rejected: ${reasonLabel(r.reason_code)}` : r.status === "approved" ? `Approved in plan ${r.applied_plan_id}` : r.status}</td>}
                </tr>))}
              </tbody>
            </table>
          </div>
        )}

        {pending && all.length > 0 && (
          <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end", marginTop: 12 }}>
            <button className="btn btn-secondary" type="button" onClick={() => setSel(new Set(all.map((r) => r.id)))}>Select all</button>
            <BusyButton busy={busy === "preview"} busyLabel="Computing…" label={`Preview ${ids.length || ""} selected`.replace("  ", " ")} className="btn btn-secondary"
              disabled={ids.length === 0 || clashes.length > 0 || (busy !== "" && busy !== "preview")} onClick={doPreview} />
            <BusyButton busy={busy === "approve"} busyLabel="Publishing…" label="Approve and publish" disabled={!fresh || (busy !== "" && busy !== "approve")} onClick={doApprove} />
            <label>Reject for<select value={reason} onChange={(e) => setReason(e.target.value as ChangeReason)}>
              {REASONS.map((r) => <option key={r.code} value={r.code}>{r.label}</option>)}</select></label>
            <BusyButton busy={busy === "reject"} busyLabel="Rejecting…" label="Reject selected" className="btn btn-secondary"
              disabled={ids.length === 0 || (busy !== "" && busy !== "reject")} onClick={doReject} />
          </div>
        )}
        {clashes.length > 0 && (
          <div className="note warn" role="status"><Icon name="alert" small={false} />
            <span>{clashes.map(([a, b]) => `#${a} and #${b}`).join("; ")}: from the same farmer and they change the same thing (or one leaves the plan). Select only one of each pair; approving one replaces the other.</span></div>
        )}
        {pending && ids.length > 0 && !fresh && clashes.length === 0 && <p className="hint">Preview the selection first: approving recomputes the plan for every farmer.</p>}

        {preview && (
          <div style={{ marginTop: 16 }}>
            <div className="sec-head"><h3>Preview: plan {preview.p.base_plan_id} with {preview.ids.length} request{preview.ids.length === 1 ? "" : "s"} applied</h3></div>
            {!fresh && clashes.length === 0 && <div className="note warn" role="status"><Icon name="alert" small={false} /><span>The selection or the published plan changed since this preview. Preview again before approving.</span></div>}
            <p className="hint">
              <strong>{rows.length}</strong> farmer{rows.length === 1 ? "" : "s"} would be affected
              {unasked > 0 ? <>: {rows.length - unasked} asked, <strong>{unasked} did not ask</strong>.</> : "; all of them asked."}
              {" "}Farmers not listed are unchanged. Nothing is saved or sent until you approve.
            </p>
            {unasked > 0 && <div className="note warn" role="status"><Icon name="alert" small={false} /><span>Approving also changes the plan, and messages, farmers who did not ask.</span></div>}
            {rows.length > 0 && (
              <div className="tablewrap"><table className="data">
                <thead><tr><th>Farmer</th><th>Asked</th><th>What changes</th><th>Payout</th></tr></thead>
                <tbody>{rows.map((r) => (
                  <tr key={r.farmerId}><td>{r.farmerId}</td><td>{r.asked ? "Yes" : "No"}</td><td>{r.why.join("; ")}</td><td style={{ fontVariantNumeric: "tabular-nums" }}>{rupees(r.payoutChange)}</td></tr>))}
                </tbody></table></div>
            )}
          </div>
        )}
      </div>
    </>
  );
}
