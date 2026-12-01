import { describe, expect, it, vi } from "vitest";

import { Aircraft, type AircraftJson } from "@/models/Aircraft";
import { CollectionSummary } from "@/models/Dashboard";
import type { ApiClient } from "@/services/ApiClient";
import { ApiError } from "@/services/ApiClient";
import type { CollectionState } from "@/services/CollectionState";
import type { DataMode } from "@/services/DataModeService";
import { DataModeService } from "@/services/DataModeService";
import { PreferenceStore } from "@/services/PreferenceStore";

import { ArchivedAircraftService } from "./ArchivedAircraftService";
import { MemoryTrackStore } from "./MemoryTrackStore";

const T0 = Date.UTC(2026, 11, 1, 10);
const MINUTE = 60_000;

function heard(icao24: string, minutes: number, registration: string | null = null, altitude = 9000) {
  return new Aircraft(icao24, icao24, registration, "A320", null, new Date(T0 + minutes * MINUTE), 48 + minutes / 1000, 2, altitude, 90, false, 230);
}

const DATABASE: AircraftJson = {
  id: "01JC0000000000000000000001",
  icao24: "3c6444",
  registration: "D-AIBD",
  model: null,
  airline: null,
  last_contact_at: null,
  latitude: null,
  longitude: null,
  altitude: null,
};

function setup(options: { mode?: DataMode; enabled?: boolean | "fails" } = {}) {
  const values = new Map<string, string>([[DataModeService.KEY, options.mode ?? "adsbfi"]]);
  const modes = new DataModeService(new PreferenceStore({ getItem: (key) => values.get(key) ?? null, setItem: (key, value) => void values.set(key, value) }));
  const get = vi.fn().mockResolvedValue(DATABASE);
  const client = { get } as unknown as ApiClient;
  const of = vi.fn(async () => {
    if (options.enabled === "fails") throw new Error("down");
    return new CollectionSummary(options.enabled === true, false, false, null, null, [], "adsbfi", 5);
  });
  const store = new MemoryTrackStore();
  const service = new ArchivedAircraftService(client, modes, store, { of } as unknown as CollectionState, () => T0 + 10 * MINUTE);
  return { service, store, get, of };
}

async function recorded(store: MemoryTrackStore) {
  await store.record("adsbfi", [heard("3c6444", 0, "F-GKXA", 3000)], T0);
  await store.record("adsbfi", [heard("3c6444", 1, "F-GKXA", 6000)], T0 + MINUTE);
  await store.record("adsbfi", [heard("3c6444", 9, "F-GKXA", 9000), heard("4ca123", 9)], T0 + 9 * MINUTE);
}

describe("ArchivedAircraftService, for a live source whose collection is off", () => {
  it("searches the aircraft the browser recorded", async () => {
    const { service, store, get } = setup();
    get.mockResolvedValue([]);
    await recorded(store);

    const found = await service.search({ icao24: "3c6444" });

    expect(found.map((item) => item.registration)).toEqual(["F-GKXA"]);
  });

  it("puts the aircraft the base holds of this source first, then the recorded ones it does not hold", async () => {
    const { service, store, get } = setup();
    get.mockResolvedValue([{ ...DATABASE, icao24: "3c6444", registration: "D-AIBD" }]);
    await recorded(store);

    const found = await service.search({});

    expect(found.map((item) => [item.id, item.registration])).toEqual([
      ["01JC0000000000000000000001", "D-AIBD"],
      ["4ca123", null],
    ]);
    expect(get).toHaveBeenCalledWith("/v1/aircraft?source=adsbfi");
  });

  it("gives at most the limit asked once both are put together", async () => {
    const { service, store, get } = setup();
    get.mockResolvedValue([{ ...DATABASE, icao24: "111111" }]);
    await recorded(store);

    expect(await service.search({ limit: 2 })).toHaveLength(2);
  });

  it("still gives the recorded aircraft when the base cannot be read", async () => {
    const { service, store, get } = setup();
    get.mockRejectedValue(new ApiError(503));
    await recorded(store);

    const found = await service.search({});

    expect(found.map((item) => item.icao24).sort()).toEqual(["3c6444", "4ca123"]);
  });

  it("asks the API for an aircraft, its observations and its flights when the base knows it by a ULID", async () => {
    const { service, store, get } = setup();
    await recorded(store);
    get.mockResolvedValue([]);

    await service.get("01JC0000000000000000000001").catch(() => undefined);
    await service.observations("01JC0000000000000000000001", { limit: 5 });
    await service.flights("01JC0000000000000000000001");

    expect(get).toHaveBeenCalledWith("/v1/aircraft/01JC0000000000000000000001?source=adsbfi");
    expect(get).toHaveBeenCalledWith("/v1/aircraft/01JC0000000000000000000001/observations?limit=5&source=adsbfi");
    expect(get).toHaveBeenCalledWith("/v1/aircraft/01JC0000000000000000000001/flights?source=adsbfi");
  });

  it("gives an aircraft recorded, by its ICAO24 address, and a 404 for one never heard", async () => {
    const { service, store } = setup();
    await recorded(store);

    expect((await service.get("3c6444")).registration).toBe("F-GKXA");
    await expect(service.get("000000")).rejects.toMatchObject({ status: 404 });
    await expect(service.get("000000")).rejects.toBeInstanceOf(ApiError);
  });

  it("gives the observations recorded, with the period and the limit asked", async () => {
    const { service, store } = setup();
    await recorded(store);

    expect(await service.observations("3c6444")).toHaveLength(3);
    expect(await service.observations("3c6444", { limit: 1 })).toHaveLength(1);
    expect(await service.observations("3c6444", { start: new Date(T0 + MINUTE) })).toHaveLength(2);
  });

  it("lists the flights told from the reports, the latest first", async () => {
    const { service, store } = setup();
    await recorded(store);

    const flights = await service.flights("3c6444");

    expect(flights).toHaveLength(1);
    expect(flights[0].id).toBe(`3c6444@${T0}`);
    expect(flights[0].registration).toBe("F-GKXA");
  });

  it("has no flight for an aircraft never heard: a 404", async () => {
    const { service } = setup();

    await expect(service.flights("000000")).rejects.toMatchObject({ status: 404 });
  });

  it("gives a flight with its trajectory, its missing segment and its figures", async () => {
    const { service, store } = setup();
    await recorded(store);

    const detail = await service.flight(`3c6444@${T0}`);

    expect(detail.trajectory).toHaveLength(3);
    expect(detail.isPartial).toBe(true);
    expect(detail.statistics.maxAltitude).toBe(9000);
  });

  it("answers 404 for a recorded flight that does not exist", async () => {
    const { service, store } = setup();
    await recorded(store);

    await expect(service.flight(`3c6444@${T0 + 1}`)).rejects.toMatchObject({ status: 404 });
    await expect(service.flight(`000000@${T0}`)).rejects.toMatchObject({ status: 404 });
  });

  it("asks the API for a flight the base knows by a ULID", async () => {
    const { service, store, get } = setup();
    await recorded(store);
    get.mockRejectedValue(new ApiError(404));

    await expect(service.flight("01JC0000000000000000000F01")).rejects.toMatchObject({ status: 404 });

    expect(get).toHaveBeenCalledWith("/v1/flights/01JC0000000000000000000F01?source=adsbfi");
  });

  it("reads the state of the collection of the source shown", async () => {
    const { service, of } = setup({ mode: "opensky" });

    await service.search({});

    expect(of).toHaveBeenCalledWith("opensky");
  });
});

describe("ArchivedAircraftService, when the API holds the data", () => {
  it("asks the API for a source that is collected", async () => {
    const { service, get } = setup({ enabled: true });

    const found = await service.get("01JC0000000000000000000001");

    expect(get).toHaveBeenCalledWith("/v1/aircraft/01JC0000000000000000000001?source=adsbfi");
    expect(found.registration).toBe("D-AIBD");
  });

  it("asks the API in the replay, without asking whether a source is collected", async () => {
    const { service, get, of } = setup({ mode: "replay" });
    get.mockResolvedValue([]);

    await service.search({ icao24: "3c64" });
    await service.observations("01A", { limit: 5 });
    await service.flights("01A");

    expect(of).not.toHaveBeenCalled();
    expect(get).toHaveBeenCalledTimes(3);
  });

  it("asks the API when it cannot tell whether the source is collected", async () => {
    const { service, get } = setup({ enabled: "fails" });
    get.mockResolvedValue([]);

    await service.search({});

    expect(get).toHaveBeenCalledWith("/v1/aircraft?source=adsbfi");
  });

  it("asks the API for a flight of a collected source", async () => {
    const { service, get } = setup({ enabled: true });
    get.mockRejectedValue(new ApiError(404));

    await expect(service.flight("01JC0000000000000000000F01")).rejects.toMatchObject({ status: 404 });

    expect(get).toHaveBeenCalledWith("/v1/flights/01JC0000000000000000000F01?source=adsbfi");
  });
});
