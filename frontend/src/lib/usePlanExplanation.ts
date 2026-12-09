import { useEffect, useState } from "react";
import type { PlanExplanation } from "./api";
import { useApp } from "../state/store";

// A plan never changes after it is saved, so one fetch per plan serves every panel that shows it.
const cache = new Map<string, Promise<PlanExplanation>>();

/** The per-farmer reasons for a saved plan (GET /plan/{id}/explain), fetched once and shared. */
export function usePlanExplanation(planId: number): { data: PlanExplanation | null; error: string } {
  const { state, actions } = useApp();
  const api = actions.api;
  const [data, setData] = useState<PlanExplanation | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    setData(null); setError("");
    if (planId < 0) return;
    const key = `${state.apiBase}#${planId}`;
    let p = cache.get(key);
    if (!p) {
      p = api.explain(planId);
      cache.set(key, p);
      p.catch(() => cache.delete(key));
    }
    p.then((r) => { if (live) setData(r); }).catch((e) => { if (live) setError(e instanceof Error ? e.message : String(e)); });
    return () => { live = false; };
  }, [api, planId, state.apiBase]);
  return { data, error };
}

/** One plain sentence on why a farmer is not on a vehicle, taken from the stored plan's own reasoning. */
export function whyNotHauled(e: { status: string; reasons: { topic: string; text: string }[]; headline: string }): string {
  const topic = e.status === "unserved" ? "constraint" : "economics";
  return e.reasons.find((r) => r.topic === topic)?.text ?? e.headline;
}
