import type { Aircraft, Observation } from "@/models/Aircraft";
import type { LiveSource } from "@/services/CollectionService";
import { type TrackPeriod, type TrackReport, TrackStore } from "@/services/TrackStore";

/**
 * A store that goes on in another one when the first cannot be used: IndexedDB can be refused in a private
 * window, or fail to open. A disk that is full is not such a failure: the reports are kept where they are
 * and the recorder frees room.
 */
export class ResilientTrackStore extends TrackStore {
  private current: TrackStore;

  constructor(
    primary: TrackStore,
    private readonly fallback: TrackStore,
  ) {
    super();
    this.current = primary;
  }

  /** Whether the store went on in the fallback. */
  get fellBack(): boolean {
    return this.current === this.fallback;
  }

  /** Whether a failure is the disk being full, which the fallback would not cure. */
  static isFull(failure: unknown): boolean {
    // By name, not by class: a DOMException is not an Error in every environment.
    return typeof failure === "object" && failure !== null && (failure as { name?: unknown }).name === "QuotaExceededError";
  }

  observations(source: LiveSource, icao24: string, period?: TrackPeriod): Promise<Observation[]> {
    return this.run((store) => store.observations(source, icao24, period));
  }

  latest(source: LiveSource): Promise<Aircraft[]> {
    return this.run((store) => store.latest(source));
  }

  find(source: LiveSource, icao24: string): Promise<Aircraft | null> {
    return this.run((store) => store.find(source, icao24));
  }

  protected write(source: LiveSource, _reports: TrackReport[], aircraft: Aircraft[], seenAt: number): Promise<void> {
    // The store in use chooses what is new by itself: it is given everything.
    return this.run((store) => store.record(source, aircraft, seenAt));
  }

  protected remove(before: number): Promise<void> {
    return this.run((store) => store.purge(before));
  }

  private async run<T>(action: (store: TrackStore) => Promise<T>): Promise<T> {
    try {
      return await action(this.current);
    } catch (failure) {
      if (this.current === this.fallback || ResilientTrackStore.isFull(failure)) throw failure;
      this.current = this.fallback;
      return action(this.current);
    }
  }
}
