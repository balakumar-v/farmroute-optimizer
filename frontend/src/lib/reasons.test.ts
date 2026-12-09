import { describe, expect, it } from "vitest";
import { groupByReason } from "./reasons";

describe("groupByReason", () => {
  it("puts farmers left out for the same reason on one line", () => {
    const g = groupByReason([
      { id: 5, crop: "cauliflower", qty: 350, why: "Hauling did not beat the doorstep price" },
      { id: 7, crop: "cauliflower", qty: 308, why: "Hauling did not beat the doorstep price" },
      { id: 24, crop: "onion", qty: 234, why: "Hauling did not beat the doorstep price (onion)" },
    ]);
    expect(g).toHaveLength(2);
    expect(g[0].ids).toBe("Farmers 5, 7");
    expect(g[0].kg).toBe(658);
    expect(g[0].crops).toBe("cauliflower");
    expect(g[1].ids).toBe("Farmer 24");
  });

  it("keeps a farmer with no reason yet, so the list never hides anyone", () => {
    const g = groupByReason([{ id: 3, crop: "tomato", qty: 100 }]);
    expect(g).toEqual([{ why: "", farmers: [{ id: 3, crop: "tomato", qty: 100 }], ids: "Farmer 3", crops: "tomato", kg: 100 }]);
  });
});
