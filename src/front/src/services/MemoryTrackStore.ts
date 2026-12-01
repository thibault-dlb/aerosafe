import type { Aircraft, Observation } from "@/models/Aircraft";
import type { LiveSource } from "@/services/CollectionService";
import { type TrackPeriod, type TrackReport, TrackStore } from "@/services/TrackStore";

interface Seen {
  aircraft: Aircraft;
  seenAt: number;
}

/**
 * The reports kept in the memory of the page, for a browser that has no IndexedDB. They are lost when the
 * page is reloaded, and only the last minutes are kept: the memory of a tab is not a disk.
 */
export class MemoryTrackStore extends TrackStore {
  static readonly WINDOW_MS = 20 * 60 * 1000;

  private readonly reports = new Map<string, TrackReport[]>();
  private readonly seen = new Map<string, Seen>();

  async observations(source: LiveSource, icao24: string, period: TrackPeriod = {}): Promise<Observation[]> {
    const start = period.start?.getTime() ?? -Infinity;
    const end = period.end?.getTime() ?? Infinity;
    const found = (this.reports.get(`${source}:${icao24}`) ?? []).filter((report) => report.at >= start && report.at <= end);
    return (period.limit === undefined ? found : found.slice(-period.limit)).map((report) => TrackStore.observation(report));
  }

  async latest(source: LiveSource): Promise<Aircraft[]> {
    return [...this.seen.entries()].filter(([key]) => key.startsWith(`${source}:`)).map(([, value]) => value.aircraft);
  }

  async find(source: LiveSource, icao24: string): Promise<Aircraft | null> {
    return this.seen.get(`${source}:${icao24}`)?.aircraft ?? null;
  }

  protected async write(source: LiveSource, reports: TrackReport[], aircraft: Aircraft[], seenAt: number): Promise<void> {
    for (const report of reports) {
      const key = `${source}:${report.icao24}`;
      const list = this.reports.get(key) ?? [];
      list.push(report);
      this.reports.set(key, list);
    }
    for (const item of aircraft) this.seen.set(`${source}:${item.icao24}`, { aircraft: item, seenAt });
    await this.remove(seenAt - MemoryTrackStore.WINDOW_MS);
  }

  protected async remove(before: number): Promise<void> {
    for (const [key, list] of this.reports) {
      // The reports of an aircraft are in time order: the old ones are at the start.
      let old = 0;
      while (old < list.length && list[old].at < before) old += 1;
      if (old === list.length) this.reports.delete(key);
      else if (old > 0) list.splice(0, old);
    }
    for (const [key, value] of this.seen) {
      if (value.seenAt < before) this.seen.delete(key);
    }
  }
}
