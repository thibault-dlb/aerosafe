import { describe, expect, it } from "vitest";

import { ScoreScale } from "./ScoreScale";

describe("ScoreScale", () => {
  it.each([
    [0, 0],
    [90, 1],
    [99, 2],
    [99.9, 3],
    [99.99, 4],
    [100, 5],
  ])("places a score of %s at %s", (score, position) => {
    expect(ScoreScale.position(score)).toBeCloseTo(position, 6);
  });

  it("keeps the decimals of the rare scores only", () => {
    expect(ScoreScale.format(42.4, "en")).toBe("42");
    expect(ScoreScale.format(99.95, "en")).toBe("99.95");
    expect(ScoreScale.format(99.9, "fr")).toBe("99,9");
    expect(ScoreScale.column(99.95, "fr")).toBe("99,950");
  });

  it("writes a share as a percentage", () => {
    expect(ScoreScale.percent(0.456, "en")).toBe("46%");
    expect(ScoreScale.percent(0.0012, "en", 1)).toBe("0.1%");
  });
});
