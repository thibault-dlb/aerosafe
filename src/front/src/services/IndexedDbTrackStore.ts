import { Aircraft, type Observation } from "@/models/Aircraft";
import type { LiveSource } from "@/services/CollectionService";
import { type TrackPeriod, type TrackReport, TrackStore } from "@/services/TrackStore";

const POINTS = "points";
const AIRCRAFT = "aircraft";
const BY_TIME = "at";
const BY_SEEN = "seenAt";

interface StoredReport extends TrackReport {
  source: LiveSource;
}

interface StoredAircraft {
  source: LiveSource;
  icao24: string;
  seenAt: number;
  registration: string | null;
  model: string | null;
  airline: string | null;
  lastContactAt: number | null;
  latitude: number | null;
  longitude: number | null;
  altitude: number | null;
  heading: number | null;
  onGround: boolean | null;
  speed: number | null;
}

/**
 * The reports kept in IndexedDB, the database of the browser: they stay after the page is reloaded or the
 * tab closed, on the disk of the visitor, for this site only. A report is stored under its source, its
 * aircraft and its time, so writing the same one twice changes nothing.
 */
export class IndexedDbTrackStore extends TrackStore {
  static readonly NAME = "aerosafe-traffic";
  private static readonly VERSION = 1;

  private opened: Promise<IDBDatabase> | null = null;

  constructor(
    private readonly factory: IDBFactory = indexedDB,
    private readonly name: string = IndexedDbTrackStore.NAME,
  ) {
    super();
  }

  /** Whether this browser has IndexedDB. Some private windows and old browsers do not. */
  static supported(): boolean {
    return typeof indexedDB !== "undefined" && indexedDB !== null;
  }

  async observations(source: LiveSource, icao24: string, period: TrackPeriod = {}): Promise<Observation[]> {
    const db = await this.open();
    const range = IDBKeyRange.bound([source, icao24, period.start?.getTime() ?? -Infinity], [source, icao24, period.end?.getTime() ?? Infinity]);
    const limit = period.limit ?? Infinity;
    const found = await new Promise<StoredReport[]>((resolve, reject) => {
      const reports: StoredReport[] = [];
      // From the newest: the latest reports are the ones asked for.
      const request = db.transaction(POINTS).objectStore(POINTS).openCursor(range, "prev");
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor || reports.length >= limit) {
          resolve(reports);
          return;
        }
        reports.push(cursor.value as StoredReport);
        cursor.continue();
      };
      request.onerror = () => reject(request.error);
    });
    return found.reverse().map((report) => TrackStore.observation(report));
  }

  async latest(source: LiveSource): Promise<Aircraft[]> {
    const db = await this.open();
    const range = IDBKeyRange.bound([source, ""], [source, "￿"]);
    const stored = await IndexedDbTrackStore.result<StoredAircraft[]>(db.transaction(AIRCRAFT).objectStore(AIRCRAFT).getAll(range));
    return stored.map((item) => IndexedDbTrackStore.aircraft(item));
  }

  async find(source: LiveSource, icao24: string): Promise<Aircraft | null> {
    const db = await this.open();
    const stored = await IndexedDbTrackStore.result<StoredAircraft | undefined>(
      db.transaction(AIRCRAFT).objectStore(AIRCRAFT).get([source, icao24]),
    );
    return stored ? IndexedDbTrackStore.aircraft(stored) : null;
  }

  protected async write(source: LiveSource, reports: TrackReport[], aircraft: Aircraft[], seenAt: number): Promise<void> {
    const db = await this.open();
    const transaction = db.transaction([POINTS, AIRCRAFT], "readwrite");
    const points = transaction.objectStore(POINTS);
    const known = transaction.objectStore(AIRCRAFT);
    for (const report of reports) points.put({ source, ...report } satisfies StoredReport);
    for (const item of aircraft) known.put(IndexedDbTrackStore.stored(source, item, seenAt));
    await IndexedDbTrackStore.finished(transaction);
  }

  protected async remove(before: number): Promise<void> {
    const db = await this.open();
    const transaction = db.transaction([POINTS, AIRCRAFT], "readwrite");
    for (const [name, index] of [
      [POINTS, BY_TIME],
      [AIRCRAFT, BY_SEEN],
    ] as const) {
      const request = transaction.objectStore(name).index(index).openCursor(IDBKeyRange.upperBound(before, true));
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) return;
        cursor.delete();
        cursor.continue();
      };
    }
    await IndexedDbTrackStore.finished(transaction);
  }

  private open(): Promise<IDBDatabase> {
    this.opened ??= new Promise((resolve, reject) => {
      const request = this.factory.open(this.name, IndexedDbTrackStore.VERSION);
      request.onupgradeneeded = () => {
        const db = request.result;
        db.createObjectStore(POINTS, { keyPath: ["source", "icao24", "at"] }).createIndex(BY_TIME, "at");
        db.createObjectStore(AIRCRAFT, { keyPath: ["source", "icao24"] }).createIndex(BY_SEEN, "seenAt");
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
      request.onblocked = () => reject(new Error("The traffic database is blocked by another tab"));
    });
    // A failed opening is tried again on the next call, not kept for good.
    this.opened.catch(() => {
      this.opened = null;
    });
    return this.opened;
  }

  private static result<T>(request: IDBRequest<T>): Promise<T> {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  private static finished(transaction: IDBTransaction): Promise<void> {
    return new Promise((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error);
    });
  }

  private static stored(source: LiveSource, item: Aircraft, seenAt: number): StoredAircraft {
    return {
      source,
      icao24: item.icao24,
      seenAt,
      registration: item.registration,
      model: item.model,
      airline: item.airline,
      lastContactAt: item.lastContactAt?.getTime() ?? null,
      latitude: item.latitude,
      longitude: item.longitude,
      altitude: item.altitude,
      heading: item.heading,
      onGround: item.onGround,
      speed: item.speed,
    };
  }

  private static aircraft(item: StoredAircraft): Aircraft {
    return new Aircraft(
      item.icao24,
      item.icao24,
      item.registration,
      item.model,
      item.airline,
      item.lastContactAt === null ? null : new Date(item.lastContactAt),
      item.latitude,
      item.longitude,
      item.altitude,
      item.heading,
      item.onGround,
      item.speed,
    );
  }
}
