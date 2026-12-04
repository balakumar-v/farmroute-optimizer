import { describe, expect, it } from "vitest";
import type { ColdIncident } from "./api";
import { ageText, farmerList, needsDecision, sparkPoints, STATUS_COLOR, STATUS_LABEL } from "./coldchain";

const inc = (id: number, severity: "warning" | "critical", status: ColdIncident["status"], opened: number) =>
  ({ id, severity, status, opened_at: opened }) as ColdIncident;

describe("cold chain helpers", () => {
  it("a silent sensor is never labelled or coloured as fine", () => {
    expect(STATUS_LABEL.stale).toMatch(/unknown/i);
    expect(STATUS_COLOR.stale).not.toBe(STATUS_COLOR.ok);
    expect(STATUS_COLOR.stale).toBe(STATUS_COLOR.excursion);
  });
  it("ages read naturally", () => {
    expect(ageText(12)).toBe("12 s ago");
    expect(ageText(600)).toBe("10 min ago");
    expect(ageText(7200)).toBe("2.0 h ago");
    expect(ageText(-1)).toBe("");
  });
  it("lists farmers, sorted, and shortens a long list", () => {
    expect(farmerList([9, 2, 5])).toBe("2, 5, 9");
    expect(farmerList([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 3)).toBe("1, 2, 3 and 7 more");
  });
  it("puts critical first and hides what is already decided", () => {
    const out = needsDecision([inc(1, "warning", "open", 10), inc(2, "critical", "open", 5), inc(3, "critical", "approved", 20), inc(4, "critical", "escalated", 8)]);
    expect(out.map((i) => i.id)).toEqual([4, 2, 1]);
  });
  it("draws the limit inside the chart even when every reading is below it", () => {
    const p = sparkPoints([{ t: 0, temp_c: 4 }, { t: 60, temp_c: 5 }], 13, 100, 30)!;
    expect(p.limitY).toBeGreaterThanOrEqual(0);
    expect(p.limitY).toBeLessThanOrEqual(30);
    expect(p.line.split(" ")).toHaveLength(2);
    expect(sparkPoints([{ t: 0, temp_c: 4 }], 13, 100, 30)).toBeNull();
  });
});
