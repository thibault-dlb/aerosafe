import { describe, expect, it, vi } from "vitest";

import { Aircraft } from "@/models/Aircraft";

import { MemoryTrackStore } from "./MemoryTrackStore";
import { ResilientTrackStore } from "./ResilientTrackStore";

const T0 = Date.UTC(2026, 11, 1, 10);
const AIRCRAFT = new Aircraft("3c6444", "3c6444", null, null, null, new Date(T0), 48.8, 2.3, 9000, 90, false, 230);

/** A store whose every call fails with the error given. */
function failing(error: Error) {
  const store = new MemoryTrackStore();
  vi.spyOn(store, "record").mockRejectedValue(error);
  vi.spyOn(store, "observations").mockRejectedValue(error);
  vi.spyOn(store, "latest").mockRejectedValue(error);
  vi.spyOn(store, "find").mockRejectedValue(error);
  vi.spyOn(store, "purge").mockRejectedValue(error);
  return store;
}

describe("ResilientTrackStore", () => {
  it("uses the first store while it works", async () => {
    const primary = new MemoryTrackStore();
    const fallback = new MemoryTrackStore();
    const store = new ResilientTrackStore(primary, fallback);

    await store.record("adsbfi", [AIRCRAFT], T0);

    expect(await primary.observations("adsbfi", "3c6444")).toHaveLength(1);
    expect(await fallback.observations("adsbfi", "3c6444")).toHaveLength(0);
    expect(await store.observations("adsbfi", "3c6444")).toHaveLength(1);
    expect((await store.find("adsbfi", "3c6444"))?.icao24).toBe("3c6444");
    expect(await store.latest("adsbfi")).toHaveLength(1);
    expect(store.fellBack).toBe(false);
  });

  it("goes on in the other store when the first cannot be used, and stays there", async () => {
    const fallback = new MemoryTrackStore();
    const store = new ResilientTrackStore(failing(new Error("IndexedDB is refused")), fallback);

    await store.record("adsbfi", [AIRCRAFT], T0);

    expect(store.fellBack).toBe(true);
    expect(await fallback.observations("adsbfi", "3c6444")).toHaveLength(1);
    expect(await store.observations("adsbfi", "3c6444")).toHaveLength(1);
  });

  it("forgets through the store in use", async () => {
    const fallback = new MemoryTrackStore();
    const store = new ResilientTrackStore(failing(new Error("refused")), fallback);
    await store.record("adsbfi", [AIRCRAFT], T0);

    await store.purge(T0 + 1);

    expect(await fallback.find("adsbfi", "3c6444")).toBeNull();
  });

  it("does not leave the first store because the disk is full: the recorder frees room", async () => {
    const full = new Error("The disk is full");
    full.name = "QuotaExceededError";
    const fallback = new MemoryTrackStore();
    const store = new ResilientTrackStore(failing(full), fallback);

    await expect(store.record("adsbfi", [AIRCRAFT], T0)).rejects.toThrow("The disk is full");

    expect(store.fellBack).toBe(false);
    expect(await fallback.find("adsbfi", "3c6444")).toBeNull();
    expect(ResilientTrackStore.isFull(full)).toBe(true);
    expect(ResilientTrackStore.isFull(new Error("other"))).toBe(false);
    expect(ResilientTrackStore.isFull("not an error")).toBe(false);
  });

  it("gives the failure when the fallback fails too", async () => {
    const store = new ResilientTrackStore(failing(new Error("first")), failing(new Error("second")));

    await expect(store.record("adsbfi", [AIRCRAFT], T0)).rejects.toThrow("second");
  });
});
