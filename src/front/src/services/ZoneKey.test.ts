import { describe, expect, it } from "vitest";

import { ZoneKey } from "./ZoneKey";

describe("ZoneKey", () => {
  it("gives the same text to two areas with the same content, whatever the object", () => {
    const first = { south: 48, west: 1.4, north: 49.3, east: 3.6 };
    const copy = { ...first };

    expect(copy).not.toBe(first);
    expect(ZoneKey.of(copy)).toBe(ZoneKey.of(first));
  });

  it("gives the same text to two circles with the same content", () => {
    const first = { latitude: 48.65, longitude: 2.5, radiusKm: 463 };

    expect(ZoneKey.of({ ...first })).toBe(ZoneKey.of(first));
  });

  it("gives another text as soon as one side of an area moves", () => {
    const area = { south: 48, west: 1.4, north: 49.3, east: 3.6 };

    for (const side of ["south", "west", "north", "east"] as const) {
      expect(ZoneKey.of({ ...area, [side]: area[side] + 0.1 })).not.toBe(ZoneKey.of(area));
    }
  });

  it("gives another text as soon as the centre or the radius of a circle changes", () => {
    const circle = { latitude: 48.65, longitude: 2.5, radiusKm: 463 };

    for (const part of ["latitude", "longitude", "radiusKm"] as const) {
      expect(ZoneKey.of({ ...circle, [part]: circle[part] + 1 })).not.toBe(ZoneKey.of(circle));
    }
  });

  it("tells the outline, the absence of zone, an area and a circle apart", () => {
    const keys = [
      ZoneKey.of("outline"),
      ZoneKey.of(null),
      ZoneKey.of({ south: 1, west: 2, north: 3, east: 4 }),
      ZoneKey.of({ latitude: 1, longitude: 2, radiusKm: 3 }),
    ];

    expect(new Set(keys).size).toBe(4);
  });
});
