import { Aircraft, Observation } from "@/models/Aircraft";
import type { LiveSource } from "@/services/CollectionService";

/** One report of an aircraft, as the source gave it: nothing is rounded or dropped. */
export interface TrackReport {
  icao24: string;
  /** Time of the report, in ms. */
  at: number;
  latitude: number;
  longitude: number;
  /** Metres. */
  altitude: number | null;
  /** Ground speed, metres per second. */
  speed: number | null;
  /** True heading, degrees from north. */
  heading: number | null;
  onGround: boolean;
}

/** What is asked of the reports of one aircraft: a period, and how many of the latest at most. */
export interface TrackPeriod {
  start?: Date;
  end?: Date;
  limit?: number;
}

/**
 * Where the browser keeps the traffic of a live source whose collection is off, so the dashboard and the
 * aircraft pages have a history to show although the base holds none. The reports are those of the
 * preview, one per aircraft and per distinct report of the source, at the precision the source gave.
 *
 * This base class decides what is kept (a report with a position, once, and only when it is newer than
 * the last one kept); the subclasses decide where.
 */
export abstract class TrackStore {
  /** How long the reports are kept: the oldest go, so the disk of the visitor never fills up. */
  static readonly RETENTION_MS = 2 * 60 * 60 * 1000;

  /** The time of the last report kept of each aircraft, to write only what is new. */
  private readonly lastAt = new Map<string, number>();

  /** The report of an aircraft of the preview, or null when it has no position or no time to put on it. */
  static report(item: Aircraft): TrackReport | null {
    if (item.latitude === null || item.longitude === null || item.lastContactAt === null) return null;
    return {
      icao24: item.icao24,
      at: item.lastContactAt.getTime(),
      latitude: item.latitude,
      longitude: item.longitude,
      altitude: item.altitude,
      speed: item.speed,
      heading: item.heading,
      onGround: item.onGround ?? false,
    };
  }

  /** An observation, in the form the aircraft pages and the history of a flight read. */
  static observation(report: TrackReport): Observation {
    return new Observation(
      new Date(report.at),
      null,
      report.latitude,
      report.longitude,
      report.altitude,
      report.speed,
      report.heading,
      report.onGround,
      null,
    );
  }

  /**
   * Keeps what the preview of `source` gave at `seenAt` (ms): the new reports, and the latest state of
   * every aircraft, with or without a position.
   */
  async record(source: LiveSource, aircraft: Aircraft[], seenAt: number): Promise<void> {
    const reports: TrackReport[] = [];
    const written = new Map<string, number>();
    for (const item of aircraft) {
      const report = TrackStore.report(item);
      if (!report) continue;
      const key = `${source}:${report.icao24}`;
      const last = this.lastAt.get(key);
      if (last !== undefined && report.at <= last) continue;
      reports.push(report);
      written.set(key, report.at);
    }
    await this.write(source, reports, aircraft, seenAt);
    for (const [key, at] of written) this.lastAt.set(key, at);
  }

  /** Forgets the reports older than `before` (ms), and the aircraft not seen since. */
  async purge(before: number): Promise<void> {
    await this.remove(before);
    this.lastAt.clear();
  }

  /** The reports of one aircraft, oldest first: the latest `limit` of the period asked. */
  abstract observations(source: LiveSource, icao24: string, period?: TrackPeriod): Promise<Observation[]>;

  /** The aircraft of a source, each as last seen. */
  abstract latest(source: LiveSource): Promise<Aircraft[]>;

  /** One aircraft as last seen, or null when the source never showed it. */
  abstract find(source: LiveSource, icao24: string): Promise<Aircraft | null>;

  protected abstract write(source: LiveSource, reports: TrackReport[], aircraft: Aircraft[], seenAt: number): Promise<void>;

  protected abstract remove(before: number): Promise<void>;
}
