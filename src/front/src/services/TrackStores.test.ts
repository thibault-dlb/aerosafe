import "fake-indexeddb/auto";

import { afterEach, describe, expect, it } from "vitest";

import { MemoryTrackStore } from "./MemoryTrackStore";
import { ResilientTrackStore } from "./ResilientTrackStore";
import { TrackStores } from "./TrackStores";

afterEach(() => TrackStores.use(null));

describe("TrackStores", () => {
  it("shares one store, which goes on in memory if IndexedDB fails", () => {
    const store = TrackStores.shared();

    expect(store).toBeInstanceOf(ResilientTrackStore);
    expect(TrackStores.shared()).toBe(store);
  });

  it("takes the store a test puts in place, and builds the default again when it is taken away", () => {
    const memory = new MemoryTrackStore();

    TrackStores.use(memory);
    expect(TrackStores.shared()).toBe(memory);

    TrackStores.use(null);
    expect(TrackStores.shared()).not.toBe(memory);
  });
});
