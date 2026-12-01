import "fake-indexeddb/auto";

import { IDBFactory } from "fake-indexeddb";
import { describe, expect, it } from "vitest";

import { Aircraft } from "@/models/Aircraft";

import { IndexedDbTrackStore } from "./IndexedDbTrackStore";
import { MemoryTrackStore } from "./MemoryTrackStore";
import { TrackStore } from "./TrackStore";

const T0 = Date.UTC(2026, 11, 1, 10);
const MINUTE = 60_000;

function heard(icao24: string, secondsAfter: number, overrides: Partial<{ lat: number | null; lon: number | null; at: number | null; altitude: number | null; registration: string | null }> = {}) {
  const at = overrides.at === undefined ? T0 + secondsAfter * 1000 : overrides.at;
  return new Aircraft(
    icao24,
    icao24,
    overrides.registration === undefined ? null : overrides.registration,
    "A320",
    null,
    at === null ? null : new Date(at),
    overrides.lat === undefined ? 48.123456789 : overrides.lat,
    overrides.lon === undefined ? 2.987654321 : overrides.lon,
    overrides.altitude === undefined ? 10972.8 : overrides.altitude,
    271.4,
    false,
    231.55,
  );
}

const STORES: [string, () => TrackStore][] = [
  ["in memory", () => new MemoryTrackStore()],
  ["in IndexedDB", () => new IndexedDbTrackStore(new IDBFactory())],
];

describe.each(STORES)("TrackStore %s", (_name, build) => {
  it("gives the reports of an aircraft back oldest first, at the precision the source gave", async () => {
    const store = build();
    await store.record("adsbfi", [heard("3c6444", 10)], T0 + 10_000);
    await store.record("adsbfi", [heard("3c6444", 15, { lat: 48.5 })], T0 + 15_000);

    const found = await store.observations("adsbfi", "3c6444");

    expect(found.map((item) => item.lastContactAt.getTime())).toEqual([T0 + 10_000, T0 + 15_000]);
    expect(found[0].latitude).toBe(48.123456789);
    expect(found[0].longitude).toBe(2.987654321);
    expect(found[0].altitude).toBe(10972.8);
    expect(found[0].speed).toBe(231.55);
    expect(found[0].heading).toBe(271.4);
    expect(found[0].onGround).toBe(false);
    expect(found[1].latitude).toBe(48.5);
  });

  it("keeps a report once, however many times the source shows it again", async () => {
    const store = build();

    await store.record("adsbfi", [heard("3c6444", 10)], T0 + 10_000);
    await store.record("adsbfi", [heard("3c6444", 10)], T0 + 15_000);
    await store.record("adsbfi", [heard("3c6444", 10)], T0 + 20_000);

    expect(await store.observations("adsbfi", "3c6444")).toHaveLength(1);
  });

  it("keeps no report for an aircraft with no position or no time, but still knows the aircraft", async () => {
    const store = build();

    await store.record("adsbfi", [heard("aaaaaa", 5, { lat: null, lon: null }), heard("bbbbbb", 5, { at: null })], T0 + 5_000);

    expect(await store.observations("adsbfi", "aaaaaa")).toEqual([]);
    expect(await store.observations("adsbfi", "bbbbbb")).toEqual([]);
    expect((await store.latest("adsbfi")).map((item) => item.icao24).sort()).toEqual(["aaaaaa", "bbbbbb"]);
  });

  it("keeps the two sources apart", async () => {
    const store = build();

    await store.record("opensky", [heard("3c6444", 10)], T0 + 10_000);
    await store.record("adsbfi", [heard("4ca123", 10)], T0 + 10_000);

    expect((await store.latest("opensky")).map((item) => item.icao24)).toEqual(["3c6444"]);
    expect((await store.latest("adsbfi")).map((item) => item.icao24)).toEqual(["4ca123"]);
    expect(await store.observations("adsbfi", "3c6444")).toEqual([]);
    expect(await store.find("opensky", "4ca123")).toBeNull();
  });

  it("gives the latest reports asked for, still oldest first", async () => {
    const store = build();
    for (let second = 0; second < 6; second++) await store.record("adsbfi", [heard("3c6444", second)], T0 + second * 1000);

    const found = await store.observations("adsbfi", "3c6444", { limit: 3 });

    expect(found.map((item) => item.lastContactAt.getTime())).toEqual([T0 + 3000, T0 + 4000, T0 + 5000]);
  });

  it("gives the reports of a period", async () => {
    const store = build();
    for (let second = 0; second < 6; second++) await store.record("adsbfi", [heard("3c6444", second)], T0 + second * 1000);

    const found = await store.observations("adsbfi", "3c6444", { start: new Date(T0 + 2000), end: new Date(T0 + 4000) });

    expect(found.map((item) => item.lastContactAt.getTime())).toEqual([T0 + 2000, T0 + 3000, T0 + 4000]);
  });

  it("knows each aircraft as last seen", async () => {
    const store = build();
    await store.record("adsbfi", [heard("3c6444", 10, { registration: null })], T0 + 10_000);
    await store.record("adsbfi", [heard("3c6444", 20, { registration: "F-GKXA", altitude: 5000 })], T0 + 20_000);

    const found = await store.find("adsbfi", "3c6444");

    expect(found?.registration).toBe("F-GKXA");
    expect(found?.altitude).toBe(5000);
    expect(found?.id).toBe("3c6444");
    expect(found?.lastContactAt?.getTime()).toBe(T0 + 20_000);
    expect(await store.find("adsbfi", "000000")).toBeNull();
  });

  it("forgets the reports older than the instant given, and the aircraft not seen since", async () => {
    const store = build();
    await store.record("adsbfi", [heard("3c6444", 0)], T0);
    await store.record("adsbfi", [heard("4ca123", 0)], T0);
    await store.record("adsbfi", [heard("3c6444", 600)], T0 + 10 * MINUTE);

    await store.purge(T0 + 5 * MINUTE);

    expect((await store.observations("adsbfi", "3c6444")).map((item) => item.lastContactAt.getTime())).toEqual([T0 + 600_000]);
    expect(await store.find("adsbfi", "4ca123")).toBeNull();
    expect((await store.latest("adsbfi")).map((item) => item.icao24)).toEqual(["3c6444"]);
  });

  it("writes again what it forgot, if the source shows it again", async () => {
    const store = build();
    await store.record("adsbfi", [heard("3c6444", 0)], T0);
    await store.purge(T0 + MINUTE);

    await store.record("adsbfi", [heard("3c6444", 0)], T0 + 2 * MINUTE);

    expect(await store.observations("adsbfi", "3c6444")).toHaveLength(1);
  });
});

describe("MemoryTrackStore", () => {
  it("keeps only the last minutes, since the memory of a page is not a disk", async () => {
    const store = new MemoryTrackStore();
    await store.record("adsbfi", [heard("3c6444", 0)], T0);

    await store.record("adsbfi", [heard("3c6444", 25 * 60)], T0 + 25 * MINUTE);

    expect((await store.observations("adsbfi", "3c6444")).map((item) => item.lastContactAt.getTime())).toEqual([T0 + 25 * MINUTE]);
  });
});

describe("IndexedDbTrackStore", () => {
  it("keeps the reports for the next opening of the database, as a reload of the page does", async () => {
    const factory = new IDBFactory();
    await new IndexedDbTrackStore(factory).record("adsbfi", [heard("3c6444", 10)], T0 + 10_000);

    const reopened = new IndexedDbTrackStore(factory);

    expect(await reopened.observations("adsbfi", "3c6444")).toHaveLength(1);
    expect((await reopened.find("adsbfi", "3c6444"))?.icao24).toBe("3c6444");
  });

  it("is supported when the browser has IndexedDB", () => {
    expect(IndexedDbTrackStore.supported()).toBe(true);
  });

  it("opens the database again after a failure", async () => {
    let attempts = 0;
    const factory = new IDBFactory();
    const flaky = {
      open: (...args: Parameters<IDBFactory["open"]>) => {
        attempts += 1;
        if (attempts === 1) throw new Error("denied");
        return factory.open(...args);
      },
    } as unknown as IDBFactory;
    const store = new IndexedDbTrackStore(flaky);

    await expect(store.find("adsbfi", "3c6444")).rejects.toThrow("denied");

    expect(await store.find("adsbfi", "3c6444")).toBeNull();
    expect(attempts).toBe(2);
  });
});
