import { describe, expect, it } from "vitest";
import { structuredFrom } from "./AssistPanel";

// The backend's Change model is strict (extra fields forbidden; 'at' takes clock and no value), so the shapes matter.
describe("structuredFrom (what the assisted form sends)", () => {
  it("sets a quantity", () => expect(structuredFrom("qty_kg", "set", "300")).toEqual({ changes: [{ field: "qty_kg", mode: "set", value: 300 }] }));
  it("more and less are a shift, less is negative", () => {
    expect(structuredFrom("qty_kg", "more", "50")).toEqual({ changes: [{ field: "qty_kg", mode: "shift", value: 50 }] });
    expect(structuredFrom("qty_kg", "less", "100,5")).toEqual({ changes: [{ field: "qty_kg", mode: "shift", value: -100.5 }] });
  });
  it("a time is 'at' with a zero-padded clock and no value", () => {
    expect(structuredFrom("ready_hr", "set", "6:30")).toEqual({ changes: [{ field: "ready_hr", mode: "at", clock: "06:30" }] });
    expect(structuredFrom("deadline_hr", "set", "14:00")).toEqual({ changes: [{ field: "deadline_hr", mode: "at", clock: "14:00" }] });
  });
  it("a time can also move by hours", () => expect(structuredFrom("deadline_hr", "less", "2")).toEqual({ changes: [{ field: "deadline_hr", mode: "shift", value: -2 }] }));
  it("leaving and rejoining are participation, with no value", () => {
    expect(structuredFrom("cancel", "set", "")).toEqual({ participation: "cancel" });
    expect(structuredFrom("rejoin", "set", "")).toEqual({ participation: "rejoin" });
  });
  it("refuses what the backend would refuse", () => {
    expect(structuredFrom("qty_kg", "set", "")).toBeNull();
    expect(structuredFrom("qty_kg", "set", "abc")).toBeNull();
    expect(structuredFrom("qty_kg", "less", "0")).toBeNull();
    expect(structuredFrom("qty_kg", "more", "-5")).toBeNull();
    expect(structuredFrom("ready_hr", "set", "6.30")).toBeNull();
    expect(structuredFrom("ready_hr", "set", "630")).toBeNull();
  });
});
