import { CollectionSummary, type CollectionSummaryJson } from "@/models/Dashboard";
import { ApiClient } from "@/services/ApiClient";
import type { LiveSource } from "@/services/CollectionService";

interface Read {
  summary: Promise<CollectionSummary>;
  at: number;
}

/**
 * Whether the collection of a live source is on, for any account: the API says so for the source it is
 * asked about, without the figures and the alerts of the dashboard. The answer is kept for a minute, so
 * the many readers of it cost one request.
 */
export class CollectionState {
  static readonly TTL_MS = 60_000;

  private static instance: CollectionState | null = null;

  private readonly reads = new Map<LiveSource, Read>();

  constructor(
    private readonly client: ApiClient = new ApiClient(),
    private readonly clock: () => number = Date.now,
  ) {}

  /** The one reader of the page, so the recorder and the pages share what it has read. */
  static shared(): CollectionState {
    CollectionState.instance ??= new CollectionState();
    return CollectionState.instance;
  }

  /** The state of the collection of `source`. */
  of(source: LiveSource): Promise<CollectionSummary> {
    const known = this.reads.get(source);
    if (known && this.clock() - known.at < CollectionState.TTL_MS) return known.summary;
    const summary = this.client.get<CollectionSummaryJson>(`/v1/dashboard/collection?source=${source}`).then((json) => CollectionSummary.fromJson(json));
    this.reads.set(source, { summary, at: this.clock() });
    // A failed reading is not kept: the next call asks again.
    summary.catch(() => {
      if (this.reads.get(source)?.summary === summary) this.reads.delete(source);
    });
    return summary;
  }
}
