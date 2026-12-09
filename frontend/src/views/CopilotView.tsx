import { useEffect, useRef, useState } from "react";
import { BusyButton, PageHead } from "../components/Shell";
import { useApp } from "../state/store";
import { groupByReason } from "../lib/reasons";

type Tone = "info" | "warn";
type Section =
  | { kind: "metrics"; title?: string; items: { label: string; value: string; hint?: string | null }[] }
  | { kind: "reasons"; title?: string; groups: { title: string; tone: Tone; detail?: string; farmers: { id: number; crop: string; qty_kg: number; why: string }[] }[] }
  | { kind: "table"; title?: string; columns: string[]; rows: string[][]; note?: string | null }
  | { kind: "list"; title?: string; tone: Tone; items: string[] }
  | { kind: "note"; tone: Tone; text: string };
type CopilotResponse = { answer: string; sections?: Section[]; read_only: boolean; plan_id?: number | null };
type Turn = { id: number; question: string; response?: CopilotResponse; error?: string };

const SUGGESTIONS = [
  "Why are some farmers not assigned vehicles?",
  "What happens if I add another refrigerated vehicle?",
  "Are there any cold-chain alerts?",
  "Compare the last two plans",
  "How much will farmers be paid?",
];

function Block({ s }: { s: Section }) {
  if (s.kind === "metrics") {
    return <div className="cp-block">{s.title && <h3>{s.title}</h3>}
      <dl className="cp-metrics">{s.items.map((m) => <div className="cp-metric" key={m.label}><dt>{m.label}</dt><dd>{m.value}</dd>{m.hint && <small>{m.hint}</small>}</div>)}</dl></div>;
  }
  if (s.kind === "reasons") {
    return <div className="cp-block">{s.title && <h3>{s.title}</h3>}
      {s.groups.map((g, i) => <div className={"cp-group " + g.tone} key={i}>
        <div className="cp-group-head"><span className={"tag " + (g.tone === "warn" ? "bad" : "warn")}>{g.tone === "warn" ? "Needs your decision" : "Not hauled"}</span><b>{g.title}</b><span className="pb-muted">{g.farmers.length} farmer{g.farmers.length === 1 ? "" : "s"}</span></div>
        {g.detail && <p className="cp-detail">{g.detail}</p>}
        <ul className="nh-why">{groupByReason(g.farmers.map((f) => ({ id: f.id, crop: f.crop, qty: f.qty_kg, why: f.why }))).map((r) => <li key={r.why + r.ids}><b>{r.ids}</b> <span className="pb-muted">{r.crops} · {Math.round(r.kg).toLocaleString("en-IN")} kg</span>{r.why && <span className="nh-reason">{r.why}</span>}</li>)}</ul>
      </div>)}</div>;
  }
  if (s.kind === "table") {
    return <div className="cp-block">{s.title && <h3>{s.title}</h3>}
      <div className="tablewrap"><table><thead><tr>{s.columns.map((c) => <th key={c}>{c}</th>)}</tr></thead>
        <tbody>{s.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{j === 0 ? <b>{c}</b> : c}</td>)}</tr>)}</tbody></table></div>
      {s.note && <p className="pb-muted">{s.note}</p>}</div>;
  }
  if (s.kind === "list") {
    return <div className="cp-block">{s.title && <h3>{s.title}</h3>}<ul className={"cp-list " + s.tone}>{s.items.map((t, i) => <li key={i}>{t}</li>)}</ul></div>;
  }
  return <div className={"note" + (s.tone === "warn" ? " warn" : "")} role="note"><span>{s.text}</span></div>;
}

export function CopilotView() {
  const { state } = useApp();
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "nearest", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }, [turns]);

  const post = async (message: string, headers: Headers) =>
    fetch(`${state.apiBase}/copilot/chat`, { method: "POST", headers, body: JSON.stringify({ message }) });

  const ask = async (text?: string) => {
    const q = (text ?? question).trim();
    if (!q || busy) return;
    const id = Date.now();
    setTurns((t) => [...t, { id, question: q }]);
    setQuestion(""); setBusy(true);
    const finish = (patch: Partial<Turn>) => setTurns((t) => t.map((x) => (x.id === id ? { ...x, ...patch } : x)));
    try {
      const headers = new Headers({ "Content-Type": "application/json" });
      const token = localStorage.getItem("farmroute.adminToken");
      if (token) headers.set("Authorization", `Bearer ${token}`);
      let res = await post(q, headers);
      if (res.status === 401) {
        const entered = window.prompt("Enter the admin token to use the FPO copilot.");
        if (entered) {
          localStorage.setItem("farmroute.adminToken", entered.trim());
          headers.set("Authorization", `Bearer ${entered.trim()}`);
          res = await post(q, headers);
        }
      }
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Request failed (${res.status}).`);
      finish({ response: data });
    } catch (e) { finish({ error: e instanceof Error ? e.message : String(e) }); }
    finally { setBusy(false); }
  };

  return <>
    <PageHead title="FPO AI Logistics Copilot" lede="Ask about the saved plan in plain words: who is not on a vehicle and why, cold-chain alerts, a single farmer, how two plans differ, payouts, or what an extra refrigerated vehicle would change. It only reads: scenarios are simulations and nothing is saved or changed." />
    <div className="sec">
      <div className="cp-suggest" role="group" aria-label="Suggested questions">
        {SUGGESTIONS.map((s) => <button key={s} className="btn btn-secondary" type="button" disabled={busy} onClick={() => void ask(s)}>{s}</button>)}
      </div>
      <div className="cp-thread" aria-live="polite">
        {turns.map((t) => <div key={t.id}>
          <p className="cp-q"><span className="tag">You asked</span> {t.question}</p>
          {t.error && <div className="note warn" role="alert"><span>{t.error}</span></div>}
          {!t.response && !t.error && <p className="pb-muted">Checking the plan…</p>}
          {t.response && <section className="cp-a">
            <div className="sec-head"><h2>Answer</h2>{t.response.plan_id != null && <span className="tag">Plan {t.response.plan_id}</span>}<span className="tag cold">Read-only</span></div>
            <p className="cp-answer">{t.response.answer}</p>
            {(t.response.sections ?? []).map((s, i) => <Block key={i} s={s} />)}
          </section>}
        </div>)}
        <div ref={endRef} />
      </div>
      <label className="cp-ask">Ask the logistics copilot
        <input value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void ask(); }} placeholder="Why is farmer 7 not assigned a vehicle?" maxLength={500} />
      </label>
      <div className="head-actions" style={{ marginTop: 10 }}>
        <BusyButton busy={busy} busyLabel="Checking…" label="Ask" disabled={!question.trim()} onClick={() => void ask()} />
        {turns.length > 0 && <button className="btn btn-secondary" type="button" disabled={busy} onClick={() => setTurns([])}>Clear</button>}
      </div>
    </div>
  </>;
}
