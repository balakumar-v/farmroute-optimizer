import { useState } from "react";
import { BusyButton } from "./Shell";
import { Icon } from "./Icon";
import type { AssistBody, AssistFarmer, AssistHow, AssistPreview } from "../lib/api";
import { lineText } from "../lib/changeRequests";
import { useApp } from "../state/store";

type Field = "qty_kg" | "ready_hr" | "deadline_hr" | "cancel" | "rejoin";
const FIELDS: { id: Field; label: string }[] = [
  { id: "qty_kg", label: "Quantity (kg)" }, { id: "ready_hr", label: "Ready time" }, { id: "deadline_hr", label: "Deadline" },
  { id: "cancel", label: "Leave the plan" }, { id: "rejoin", label: "Rejoin the plan" },
];
const OPERATOR_KEY = "farmroute.operatorName";

/** Build the structured request the form path sends. Times are "HH:MM" on the plan day, or a shift in hours. */
export function structuredFrom(field: Field, how: "set" | "more" | "less", value: string): AssistBody["structured"] | null {
  if (field === "cancel") return { participation: "cancel" };
  if (field === "rejoin") return { participation: "rejoin" };
  const v = value.trim().replace(",", ".");
  if (field !== "qty_kg" && how === "set") {
    const m = /^(\d{1,2}):(\d{2})$/.exec(v);
    return m ? { changes: [{ field, mode: "at", clock: `${m[1].padStart(2, "0")}:${m[2]}` }] } : null;
  }
  const n = parseFloat(v);
  if (!isFinite(n) || n <= 0) return null;
  return { changes: [{ field, mode: how === "set" ? "set" : "shift", value: how === "less" ? -n : n }] };
}

/** An operator makes a request for a farmer who cannot (or would rather not) use the app: look the farmer up, type or
 *  fill in the change, read it back to them, and record how they agreed. It then waits in the queue below like any
 *  other request, marked as made by the operator. Nothing changes until it is approved there. */
export function AssistPanel({ onSent }: { onSent: () => void }) {
  const { actions } = useApp();
  const api = actions.api;
  const [operator, setOperator] = useState(() => localStorage.getItem(OPERATOR_KEY) ?? "");
  const [fid, setFid] = useState("");
  const [farmer, setFarmer] = useState<AssistFarmer | null>(null);
  const [mode, setMode] = useState<"form" | "text">("form");
  const [field, setField] = useState<Field>("qty_kg");
  const [how, setHow] = useState<"set" | "more" | "less">("set");
  const [value, setValue] = useState("");
  const [text, setText] = useState("");
  const [allows, setAllows] = useState(false);
  const [result, setResult] = useState<AssistPreview | null>(null);
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name); setErr("");
    try { await fn(); } catch (e) { setErr(e instanceof Error ? e.message : String(e)); } finally { setBusy(""); }
  };
  const reset = () => { setResult(null); setValue(""); setText(""); setAllows(false); };
  const lookup = () => run("lookup", async () => {
    const id = parseInt(fid, 10);
    if (!(id > 0)) throw new Error("Enter the farmer's ID.");
    localStorage.setItem(OPERATOR_KEY, operator.trim());
    reset(); setFarmer(await api.assistFarmer(id));
  });
  const preview = () => run("preview", async () => {
    if (!farmer) return;
    const body: AssistBody = { farmer_id: farmer.farmer_id, operator: operator.trim() };
    if (mode === "text") { body.message = text.trim(); body.farmer_allows_ai = allows; }
    else {
      const s = structuredFrom(field, how, value);
      if (!s) throw new Error(field === "qty_kg" || how !== "set" ? "Enter a number above zero." : "Enter the time as HH:MM, for example 06:30.");
      body.structured = s;
    }
    setResult(await api.assistPreview(body));
    setFarmer(await api.assistFarmer(farmer.farmer_id));   // the farmer may now have agreed to the AI
  });
  const agreed = (h: AssistHow) => run("confirm", async () => {
    if (!result?.request_id) return;
    await api.assistConfirm(result.request_id, h);
    actions.toast("ok", `Sent for farmer ${farmer?.farmer_id}. It waits below for your approval.`);
    reset(); onSent();
    if (farmer) setFarmer(await api.assistFarmer(farmer.farmer_id));
  });
  const discard = () => run("cancel", async () => {
    if (result?.request_id) await api.assistCancel(result.request_id);
    reset();
  });

  const needsAiYes = mode === "text" && farmer !== null && !farmer.ai_allowed;
  const canPreview = operator.trim() !== "" && farmer !== null && farmer.window_open
    && (mode === "form" ? (field === "cancel" || field === "rejoin" || value.trim() !== "") : text.trim() !== "" && (!needsAiYes || allows));
  const confirmable = result?.status === "confirm" && result.request_id !== undefined;

  return (
    <details className="pb-more" style={{ marginTop: 16 }}>
      <summary>Make a request for a farmer (assisted mode)</summary>
      <p className="hint">For a farmer who cannot use the app. You enter the change, read it back to them, and record how they agreed. It is sent in your name and still needs your approval below.</p>
      {err && <div className="note warn" role="alert"><Icon name="alert" small={false} /><span>{err}</span></div>}
      <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end" }}>
        <label>Your name<input value={operator} maxLength={60} onChange={(e) => setOperator(e.target.value)} placeholder="who is typing" /></label>
        <label>Farmer ID<input inputMode="numeric" value={fid} onChange={(e) => setFid(e.target.value)} style={{ width: 90 }} /></label>
        <BusyButton busy={busy === "lookup"} busyLabel="Looking…" label="Look up" icon="play" className="btn btn-secondary" disabled={busy !== "" || operator.trim() === "" || fid.trim() === ""} onClick={lookup} />
      </div>
      {farmer && (
        <div style={{ marginTop: 12 }}>
          <p className="hint">
            <strong>Farmer {farmer.farmer_id}</strong> · {farmer.crop} · {farmer.active ? "in the plan" : "out of the plan"} · now <strong>{farmer.current.qty}</strong>, ready {farmer.current.ready}, deadline {farmer.current.deadline}.
            {farmer.waiting.length > 0 && <> {farmer.waiting.length} request{farmer.waiting.length === 1 ? " is" : "s are"} already waiting for this farmer.</>}
            {!farmer.window_open && <> Requests are closed right now.</>}
          </p>
          <div className="head-actions" style={{ flexWrap: "wrap", gap: 8, alignItems: "flex-end" }}>
            <label>How<select value={mode} onChange={(e) => { setMode(e.target.value as "form" | "text"); setResult(null); }}>
              <option value="form">Fill in the form</option><option value="text">Type what the farmer says (AI reads it)</option></select></label>
            {mode === "form" ? (<>
              <label>Change<select value={field} onChange={(e) => { setField(e.target.value as Field); setResult(null); }}>{FIELDS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}</select></label>
              {(field === "qty_kg" || field === "ready_hr" || field === "deadline_hr") && (<>
                <label>{field === "qty_kg" ? "Make it" : "Make it"}<select value={how} onChange={(e) => { setHow(e.target.value as "set" | "more" | "less"); setResult(null); }}>
                  <option value="set">{field === "qty_kg" ? "exactly" : "at (HH:MM)"}</option>
                  <option value="more">{field === "qty_kg" ? "more by (kg)" : "later by (hours)"}</option>
                  <option value="less">{field === "qty_kg" ? "less by (kg)" : "earlier by (hours)"}</option></select></label>
                <label>Value<input value={value} onChange={(e) => { setValue(e.target.value); setResult(null); }} style={{ width: 100 }} placeholder={field !== "qty_kg" && how === "set" ? "06:30" : "100"} /></label>
              </>)}
            </>) : (
              <label style={{ flex: 1, minWidth: 240 }}>What the farmer said<input value={text} maxLength={300} onChange={(e) => { setText(e.target.value); setResult(null); }} placeholder="e.g. 100 kg less, ready at 7 in the morning" /></label>
            )}
          </div>
          {needsAiYes && (
            <label style={{ flexDirection: "row", gap: 8, alignItems: "flex-start", marginTop: 8 }}>
              <input type="checkbox" checked={allows} onChange={(e) => setAllows(e.target.checked)} style={{ width: 20, minHeight: 20 }} />
              <span>The farmer has said yes to an AI service reading what I type for them. Their farmer ID, name, phone and PIN are not sent. This is recorded, and they can withdraw it in the app.</span>
            </label>
          )}
          <div className="head-actions" style={{ marginTop: 10 }}>
            <BusyButton busy={busy === "preview"} busyLabel="Checking…" label="Check the change" disabled={!canPreview || (busy !== "" && busy !== "preview")} onClick={preview} />
          </div>
        </div>
      )}
      {result && !confirmable && result.message && <div className="note warn" role="status"><Icon name="alert" small={false} /><span>{result.message}</span></div>}
      {confirmable && result && (
        <div className="note" role="status" style={{ marginTop: 12, display: "block" }}>
          <strong>Read this to the farmer:</strong>
          <p style={{ fontSize: 18, margin: "6px 0" }}>{result.read_back}</p>
          <ul>{result.changes?.map((c) => <li key={c.field}>{lineText(c)}</li>)}</ul>
          <div className="head-actions" style={{ flexWrap: "wrap", gap: 8 }}>
            <BusyButton busy={false} busyLabel="" label="Farmer agreed, in person" className="btn btn-primary" disabled={busy !== ""} onClick={() => void agreed("read_back_in_person")} />
            <BusyButton busy={false} busyLabel="" label="Farmer agreed, on the phone" className="btn btn-primary" disabled={busy !== ""} onClick={() => void agreed("read_back_by_phone")} />
            <button className="btn btn-secondary" type="button" disabled={busy !== ""} onClick={() => void discard()}>Farmer did not agree: discard</button>
          </div>
        </div>
      )}
    </details>
  );
}
