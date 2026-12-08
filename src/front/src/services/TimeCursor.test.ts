import { describe, expect, it } from "vitest";

import { TimeCursor } from "./TimeCursor";

describe("TimeCursor", () => {
  it("reads the instant under the pointer and keeps it on the axis", () => {
    expect(TimeCursor.at(50, 0, 100, [1000, 2000])).toBe(1500);
    expect(TimeCursor.at(-20, 0, 100, [1000, 2000])).toBe(1000);
    expect(TimeCursor.at(140, 0, 100, [1000, 2000])).toBe(2000);
  });

  it("finds the nearest point, unless the chart has a hole there", () => {
    expect(TimeCursor.nearest([0, 30_000, 60_000], 40_000)).toBe(1);
    expect(TimeCursor.nearest([0, 300_000], 150_000)).toBeNull();
    expect(TimeCursor.nearest([], 0)).toBeNull();
  });
});
