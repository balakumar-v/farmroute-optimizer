import { useState } from "react";
import { BusyButton, PageHead } from "../components/Shell";
import { useApp } from "../state/store";

type CopilotResponse = { answer: string; tool: Record<string, unknown>; read_only: boolean };

export function CopilotView() {
  const { state } = useApp();
  const [question, setQuestion] = useState("");
  const [response, setResponse] = useState<CopilotResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ask = async () => {
    if (!question.trim() || busy) return;
    setBusy(true); setError(""); setResponse(null);
    try {
      const headers = new Headers({ "Content-Type": "application/json" });
      const token = localStorage.getItem("farmroute.adminToken");
      if (token) headers.set("Authorization", `Bearer ${token}`);
      let res = await fetch(`${state.apiBase}/copilot/chat`, { method: "POST", headers, body: JSON.stringify({ message: question.trim() }) });
      if (res.status === 401) {
        const entered = window.prompt("Enter the admin token to use the FPO copilot.");
        if (entered) {
          localStorage.setItem("farmroute.adminToken", entered.trim());
          headers.set("Authorization", `Bearer ${entered.trim()}`);
          res = await fetch(`${state.apiBase}/copilot/chat`, { method: "POST", headers, body: JSON.stringify({ message: question.trim() }) });
        }
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `Request failed (${res.status}).`);
      setResponse(data);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  };
  const tool = response?.tool || {};
  const entries = tool.incidents as Array<Record<string, unknown>> | undefined;
  const plans = tool.plans as Array<Record<string, unknown>> | undefined;
  const payouts = tool.payouts as Array<Record<string, unknown>> | undefined;
  const farmers = tool.unassigned_farmers as Array<Record<string, unknown>> | undefined;
  return <>
    <PageHead title="FPO AI Logistics Copilot" lede="Ask operational questions about the saved plan, farmer allocations, cold-chain incidents, plan comparisons and payout estimates. The copilot is read-only; scenario simulations do not save a plan or change the fleet." />
    <div className="sec">
      <label>Ask the logistics copilot
        <input value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void ask(); }} placeholder="Why are 15 farmers not assigned vehicles?" maxLength={500} />
      </label>
      <div className="head-actions" style={{ marginTop: 10 }}>
        <BusyButton busy={busy} busyLabel="Checking…" label="Ask" disabled={!question.trim()} onClick={() => void ask()} />
        <button className="btn btn-secondary" type="button" onClick={() => { setQuestion("What happens if I add another refrigerated vehicle?"); }}>Try vehicle scenario</button>
      </div>
      {error && <div className="note warn" role="alert">{error}</div>}
      {response && <section className="note" style={{ display: "block", marginTop: 16 }} role="status">
        <div className="sec-head"><h2>Answer</h2><span className="tag">Read-only</span></div>
        <p style={{ fontSize: 16, lineHeight: 1.6 }}>{response.answer}</p>
        {typeof tool.plan_id === "number" && <p><strong>Plan:</strong> {String(tool.plan_id)}</p>}
        {typeof tool.assigned_count === "number" && <p><strong>Assigned:</strong> {String(tool.assigned_count)} · <strong>Unassigned:</strong> {String(tool.unassigned_count)}</p>}
        {farmers && farmers.length > 0 && <div><strong>Unassigned farmer details</strong>{farmers.map((f, i) => <p key={i}>Farmer {String(f.farmer_id)} — {String(f.reason)}</p>)}</div>}
        {entries && entries.length > 0 && <div><strong>Active cold-chain incidents</strong>{entries.map((incident, i) => {
          const details = (incident.details || {}) as Record<string, unknown>;
          return <p key={i}>Vehicle {String(incident.vehicle_id)} · {String(incident.severity)} · {String(incident.kind)}: {String(details.explanation || incident.kind)}</p>;
        })}</div>}
        {plans && <div><strong>Compared saved plans</strong>{plans.map((plan, i) => <p key={i}>Plan {String(plan.plan_id)} — {Object.entries((plan.summary || {}) as Record<string, unknown>).map(([key, value]) => `${key.replaceAll("_", " ")}: ${String(value)}`).join(" · ")}</p>)}</div>}
        {!!tool.diff && <div><strong>Metric differences</strong>{Object.entries(tool.diff as Record<string, { older: unknown; newer: unknown; change: unknown }>).map(([key, value]) => <p key={key}>{key.replaceAll("_", " ")}: {String(value.older)} → {String(value.newer)}{value.change !== null ? ` (change ${String(value.change)})` : ""}</p>)}</div>}
        {typeof tool.virtual_vehicle === "string" && <div><p><strong>Scenario:</strong> {tool.virtual_vehicle}. Simulation saved: {String(tool.simulation_saved)}.</p>
          {!!tool.metric_diff && <div><strong>Changes versus the saved plan</strong>{Object.entries(tool.metric_diff as Record<string, { baseline: unknown; scenario: unknown; change: unknown }>).map(([key, value]) => <p key={key}>{key.replaceAll("_", " ")}: {String(value.baseline)} → {String(value.scenario)} (change {String(value.change)})</p>)}</div>}
        </div>}
        {payouts && <p><strong>Payout estimates retrieved:</strong> {payouts.length}</p>}
      </section>}
    </div>
  </>;
}
