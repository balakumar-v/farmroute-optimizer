/** Farmers left out for the same reason read better as one line than as a dozen copies of the same sentence. */
export interface WhyItem { id: number; crop: string; qty: number; why?: string }
export interface WhyGroup { why: string; farmers: WhyItem[]; ids: string; crops: string; kg: number }

export function groupByReason(items: WhyItem[]): WhyGroup[] {
  const m = new Map<string, WhyItem[]>();
  for (const it of items) { const k = it.why ?? ""; m.set(k, [...(m.get(k) ?? []), it]); }
  return [...m.entries()].map(([why, farmers]) => ({
    why, farmers,
    ids: (farmers.length === 1 ? "Farmer " : "Farmers ") + farmers.map((f) => f.id).join(", "),
    crops: [...new Set(farmers.map((f) => f.crop))].join(", "),
    kg: farmers.reduce((a, f) => a + f.qty, 0),
  }));
}
