import type { Aircraft } from "@/models/Aircraft";
import type { CollectionSummary } from "@/models/Dashboard";
import { AircraftService } from "@/services/AircraftService";
import { CollectionState } from "@/services/CollectionState";
import type { LiveSource } from "@/services/CollectionService";
import { ResilientTrackStore } from "@/services/ResilientTrackStore";
import { TrackStore } from "@/services/TrackStore";
import { TrackStores } from "@/services/TrackStores";

/** What the recorder reads the traffic of a source from. */
export interface LiveReader {
  preview(source: LiveSource): Promise<Aircraft[]>;
}

/** What tells the recorder whether a source is collected. */
export interface CollectionWatch {
  of(source: LiveSource): Promise<CollectionSummary>;
}

const SOURCES: LiveSource[] = ["opensky", "adsbfi"];

/**
 * Keeps in the browser the traffic of every live source whose collection is off, whatever the page shows,
 * so a dashboard or an aircraft page has a history although the base holds none. A source that is
 * collected is left alone: the base has its history.
 *
 * It reads each source through the preview, at the pace of its collection, and keeps every report. It
 * only runs while a page of the application is open: nothing is recorded between two visits.
 */
export class TrafficRecorder {
  /** The pace of each source until the dashboard tells it. */
  static readonly PERIOD_MS: Record<LiveSource, number> = { opensky: 30_000, adsbfi: 5_000 };
  /** The wait after a failure: the source may be refusing requests for a while. */
  static readonly RETRY_MS = 30_000;
  /** How often a source that is collected is looked at again, in case the collection is stopped. */
  static readonly COLLECTED_MS = 60_000;
  /** How often the reports older than the retention are forgotten. */
  static readonly PURGE_EVERY_MS = 5 * 60_000;

  private readonly timers = new Map<LiveSource, ReturnType<typeof setTimeout>>();
  private readonly recording = new Set<LiveSource>();
  private running = false;
  /** Which start the loops belong to: a loop of a start that was stopped must never go on. */
  private generation = 0;
  private lastPurgeAt = -Infinity;

  constructor(
    private readonly reader: LiveReader,
    private readonly watch: CollectionWatch,
    private readonly store: TrackStore,
    private readonly clock: () => number = Date.now,
    private readonly retentionMs: number = TrackStore.RETENTION_MS,
  ) {}

  /** The recorder of the application: the real API, and the store of the page. */
  static create(): TrafficRecorder {
    const aircraft = new AircraftService();
    return new TrafficRecorder({ preview: (source) => aircraft.preview(source) }, CollectionState.shared(), TrackStores.shared());
  }

  start(): void {
    if (this.running) return;
    this.running = true;
    const generation = ++this.generation;
    for (const source of SOURCES) void this.cycle(source, generation);
  }

  stop(): void {
    this.running = false;
    this.generation += 1;
    for (const timer of this.timers.values()) clearTimeout(timer);
    this.timers.clear();
    this.recording.clear();
  }

  /** Whether the traffic of this source is being recorded now, because its collection is off. */
  isRecording(source: LiveSource): boolean {
    return this.recording.has(source);
  }

  private alive(generation: number): boolean {
    return this.running && generation === this.generation;
  }

  private async cycle(source: LiveSource, generation: number): Promise<void> {
    let wait = TrafficRecorder.PERIOD_MS[source];
    try {
      const state = await this.watch.of(source);
      if (!this.alive(generation)) return;
      if (state.enabled) {
        this.recording.delete(source);
        wait = TrafficRecorder.COLLECTED_MS;
      } else {
        if (state.periodSeconds) wait = state.periodSeconds * 1000;
        const aircraft = await this.reader.preview(source);
        if (!this.alive(generation)) return;
        this.recording.add(source);
        await this.store.record(source, aircraft, this.clock());
        await this.purgeWhenDue();
      }
    } catch (failure) {
      wait = Math.max(wait, TrafficRecorder.RETRY_MS);
      if (ResilientTrackStore.isFull(failure)) await this.makeRoom();
    }
    if (this.alive(generation)) {
      clearTimeout(this.timers.get(source));
      this.timers.set(source, setTimeout(() => void this.cycle(source, generation), wait));
    }
  }

  private async purgeWhenDue(): Promise<void> {
    const now = this.clock();
    if (now - this.lastPurgeAt < TrafficRecorder.PURGE_EVERY_MS) return;
    this.lastPurgeAt = now;
    await this.store.purge(now - this.retentionMs);
  }

  /** The disk is full: the older half of what is kept goes, and recording goes on. */
  private async makeRoom(): Promise<void> {
    try {
      await this.store.purge(this.clock() - this.retentionMs / 2);
    } catch {
      // Nothing more can be done now: the next cycle tries again.
    }
  }
}
