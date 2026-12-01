import { describe, expect, it } from "vitest";

import { Aircraft } from "@/models/Aircraft";

import { ArchiveSearch } from "./ArchiveSearch";

const NOW = Date.UTC(2026, 11, 1, 10);

function aircraft(icao24: string, secondsAgo: number | null, overrides: Partial<{ registration: string | null; airline: string | null; lat: number | null; lon: number | null }> = {}) {
  return new Aircraft(
    icao24,
    icao24,
    overrides.registration === undefined ? null : overrides.registration,
    null,
    overrides.airline === undefined ? null : overrides.airline,
    secondsAgo === null ? null : new Date(NOW - secondsAgo * 1000),
    overrides.lat === undefined ? 48.8 : overrides.lat,
    overrides.lon === undefined ? 2.3 : overrides.lon,
  );
}

const FLEET = [
  aircraft("3c6444", 10, { registration: "D-AIBD", airline: "Lufthansa" }),
  aircraft("3c6445", 5, { registration: "D-AIBE", airline: "Lufthansa" }),
  aircraft("4ca123", 600, { registration: "EI-DEF", airline: "Ryanair", lat: 53.4, lon: -6.2 }),
  aircraft("39abcd", 20, { registration: null, airline: null, lat: null, lon: null }),
  aircraft("a1b2c3", null, { registration: "N123AB" }),
];

const found = (search: Parameters<typeof ArchiveSearch.run>[1]) => ArchiveSearch.run(FLEET, search, NOW).map((item) => item.icao24);

describe("ArchiveSearch", () => {
  it("gives every aircraft when nothing is asked, the most recently heard first", () => {
    expect(found({})).toEqual(["3c6445", "3c6444", "39abcd", "4ca123", "a1b2c3"]);
  });

  it("matches the start of the ICAO24 address, in either case", () => {
    expect(found({ icao24: "3c64" })).toEqual(["3c6445", "3c6444"]);
    expect(found({ icao24: "3C6444" })).toEqual(["3c6444"]);
    expect(found({ icao24: "6444" })).toEqual([]);
  });

  it("matches a part of the registration, whatever the case, and none when there is no registration", () => {
    expect(found({ registration: "aib" })).toEqual(["3c6445", "3c6444"]);
    expect(found({ registration: "N123" })).toEqual(["a1b2c3"]);
  });

  it("matches a part of the airline", () => {
    expect(found({ airline: "ryan" })).toEqual(["4ca123"]);
    expect(found({ airline: "lufthansa" })).toEqual(["3c6445", "3c6444"]);
  });

  it("keeps the aircraft whose latest position is in the area, and drops those with no position", () => {
    const paris = { south: 48, west: 1.4, north: 49.3, east: 3.6 };

    expect(found({ area: paris })).toEqual(["3c6445", "3c6444", "a1b2c3"]);
    expect(found({ area: { south: 53, west: -7, north: 54, east: -6 } })).toEqual(["4ca123"]);
  });

  it("keeps the aircraft heard in the last seconds, and drops those never heard", () => {
    expect(found({ heardWithinSeconds: 30 })).toEqual(["3c6445", "3c6444", "39abcd"]);
    expect(found({ heardWithinSeconds: 3600 })).toEqual(["3c6445", "3c6444", "39abcd", "4ca123"]);
  });

  it("needs every criterion to match", () => {
    expect(found({ icao24: "3c64", registration: "AIBE", airline: "lufthansa", heardWithinSeconds: 30 })).toEqual(["3c6445"]);
    expect(found({ icao24: "3c64", airline: "ryanair" })).toEqual([]);
  });

  it("gives at most the limit asked, and fifty when none is", () => {
    expect(found({ limit: 2 })).toEqual(["3c6445", "3c6444"]);
    const many = Array.from({ length: 80 }, (_, index) => aircraft(index.toString(16).padStart(6, "0"), index));

    expect(ArchiveSearch.run(many, {}, NOW)).toHaveLength(ArchiveSearch.DEFAULT_LIMIT);
  });

  it("orders aircraft heard at the same time by address", () => {
    const same = [aircraft("bbbbbb", 5), aircraft("aaaaaa", 5)];

    expect(ArchiveSearch.run(same, {}, NOW).map((item) => item.icao24)).toEqual(["aaaaaa", "bbbbbb"]);
  });
});
