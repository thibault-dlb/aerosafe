import { IndexedDbTrackStore } from "@/services/IndexedDbTrackStore";
import { MemoryTrackStore } from "@/services/MemoryTrackStore";
import { ResilientTrackStore } from "@/services/ResilientTrackStore";
import type { TrackStore } from "@/services/TrackStore";

/** The one store of the page, shared by the recorder and the pages that read what it kept. */
export class TrackStores {
  private static current: TrackStore | null = null;

  /** IndexedDB, and the memory of the page when the browser does not give it. */
  static shared(): TrackStore {
    TrackStores.current ??= IndexedDbTrackStore.supported()
      ? new ResilientTrackStore(new IndexedDbTrackStore(), new MemoryTrackStore())
      : new MemoryTrackStore();
    return TrackStores.current;
  }

  /** Puts another store in place, or none to build the default again: for the tests. */
  static use(store: TrackStore | null): void {
    TrackStores.current = store;
  }
}
