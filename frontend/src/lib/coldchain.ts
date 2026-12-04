import type { ColdIncident, VehicleStatus } from "./api";

export const STATUS_LABEL: Record<VehicleStatus, string> = {
  ok: "Within limit", excursion: "Too warm", stale: "Not reporting: temperature unknown", sensor_fault: "Sensor fault", no_data: "No sensor data",
};
export const KIND_LABEL: Record<ColdIncident["kind"], string> = {
  excursion: "Temperature over the limit", stale_sensor: "Sensor stopped reporting", sensor_fault: "Impossible sensor value",
};
export const REJECT_LABEL: Record<string, string> = {
  false_alarm: "False alarm", trip_finished: "Trip already finished", sensor_replaced: "Sensor replaced or moved", other: "Other",
};
/** Colour for a status. A silent sensor is as serious as a hot one: it is never shown as fine. */
export const STATUS_COLOR: Record<VehicleStatus, string> = { ok: "#1a6b3a", excursion: "#b00020", stale: "#b00020", sensor_fault: "#8a5a00", no_data: "#5f6b66" };

export function ageText(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "";
  if (seconds < 90) return `${Math.round(seconds)} s ago`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} min ago`;
  return `${(seconds / 3600).toFixed(1)} h ago`;
}

export function farmerList(ids: number[], max = 8): string {
  const sorted = [...ids].sort((a, b) => a - b);
  return sorted.slice(0, max).join(", ") + (sorted.length > max ? ` and ${sorted.length - max} more` : "");
}

/** Points for a small line chart of the readings, with the limit as a reference. y grows upward on screen. */
export function sparkPoints(series: { t: number; temp_c: number }[], limit: number, w: number, h: number): { line: string; limitY: number } | null {
  if (series.length < 2) return null;
  const ts = series.map((p) => p.t), vs = [...series.map((p) => p.temp_c), limit];
  const t0 = Math.min(...ts), t1 = Math.max(...ts), lo = Math.min(...vs) - 1, hi = Math.max(...vs) + 1;
  const x = (t: number) => (t1 === t0 ? 0 : ((t - t0) / (t1 - t0)) * w);
  const y = (v: number) => h - ((v - lo) / (hi - lo)) * h;
  return { line: series.map((p) => `${x(p.t).toFixed(1)},${y(p.temp_c).toFixed(1)}`).join(" "), limitY: y(limit) };
}

/** Which incidents want a decision now, worst first. */
export function needsDecision(list: ColdIncident[]): ColdIncident[] {
  return list.filter((i) => i.status === "open" || i.status === "escalated")
    .sort((a, b) => Number(b.severity === "critical") - Number(a.severity === "critical") || b.opened_at - a.opened_at);
}
