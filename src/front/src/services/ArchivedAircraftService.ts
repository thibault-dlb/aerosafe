import type { Aircraft, Observation } from "@/models/Aircraft";
import type { Flight, FlightDetail } from "@/models/Flight";
import { AircraftService, type AircraftSearch, type ObservationPeriod } from "@/services/AircraftService";
import { ApiClient, ApiError } from "@/services/ApiClient";
import { ArchiveSearch } from "@/services/ArchiveSearch";
import { CollectionState } from "@/services/CollectionState";
import type { LiveSource } from "@/services/CollectionService";
import { DataModeService } from "@/services/DataModeService";
import { FlightHistory } from "@/services/FlightHistory";
import { TrackFlights } from "@/services/TrackFlights";
import type { TrackStore } from "@/services/TrackStore";
import { TrackStores } from "@/services/TrackStores";

/**
 * The aircraft and flights of the pages, for a visitor who may look at a live source whose collection is
 * off. The base holds nothing of such a source, so its aircraft, observations and flights are read from
 * what the browser recorded of it. The replay and a collected source are answered by the API, as before.
 *
 * An aircraft is known by its ICAO24 address here, and a flight by that address and the time of its first
 * report: the recorder has no other key to give.
 */
export class ArchivedAircraftService extends AircraftService {
  /** The identifier of an aircraft known by the recorder. The ones of the base are ULIDs. */
  private static readonly ADDRESS = /^[0-9a-f]{6}$/;

  constructor(
    client: ApiClient = new ApiClient(),
    modes: DataModeService = new DataModeService(),
    private readonly store: TrackStore = TrackStores.shared(),
    private readonly state: CollectionState = CollectionState.shared(),
    private readonly clock: () => number = Date.now,
  ) {
    super(client, modes);
  }

  override async search(search: AircraftSearch): Promise<Aircraft[]> {
    const source = await this.archive();
    if (!source) return super.search(search);
    const recorded = ArchiveSearch.run(await this.store.latest(source), search, this.clock());
    // The base may hold aircraft of this source from a time it was collected: they come first.
    const stored = await super.search(search).catch((): Aircraft[] => []);
    const known = new Set(stored.map((item) => item.icao24));
    return [...stored, ...recorded.filter((item) => !known.has(item.icao24))].slice(0, search.limit ?? ArchiveSearch.DEFAULT_LIMIT);
  }

  override async get(aircraftId: string): Promise<Aircraft> {
    const source = await this.archiveOf(aircraftId);
    if (!source) return super.get(aircraftId);
    return this.known(source, aircraftId);
  }

  override async observations(aircraftId: string, period: ObservationPeriod = {}): Promise<Observation[]> {
    const source = await this.archiveOf(aircraftId);
    if (!source) return super.observations(aircraftId, period);
    return this.store.observations(source, aircraftId, period);
  }

  override async flights(aircraftId: string): Promise<Flight[]> {
    const source = await this.archiveOf(aircraftId);
    if (!source) return super.flights(aircraftId);
    const aircraft = await this.known(source, aircraftId);
    return TrackFlights.summaries(aircraft, await this.store.observations(source, aircraftId, { limit: FlightHistory.LIMIT }), this.clock());
  }

  override async flight(flightId: string): Promise<FlightDetail> {
    const parsed = TrackFlights.parse(flightId);
    const source = parsed ? await this.archive() : null;
    // A flight of the base has a ULID, not the address and the start of a recorded one.
    if (!source || !parsed) return super.flight(flightId);
    const aircraft = await this.known(source, parsed.icao24);
    const flights = TrackFlights.split(await this.store.observations(source, parsed.icao24, { limit: FlightHistory.LIMIT }));
    const found = flights.find((observations) => observations[0].lastContactAt.getTime() === parsed.startedAt);
    if (!found) throw new ApiError(404);
    return TrackFlights.detail(aircraft, found, this.clock());
  }

  /** The source whose recording answers for this aircraft, or null when the API does: the base knows it by a ULID. */
  private async archiveOf(aircraftId: string): Promise<LiveSource | null> {
    return ArchivedAircraftService.ADDRESS.test(aircraftId) ? this.archive() : null;
  }

  /** The live source whose recorded traffic answers, or null when the API does. */
  private async archive(): Promise<LiveSource | null> {
    const mode = this.modes.current();
    if (mode === "replay") return null;
    try {
      return (await this.state.of(mode)).enabled ? null : mode;
    } catch {
      // Without the state of the collection the API is asked, and says what is wrong.
      return null;
    }
  }

  private async known(source: LiveSource, icao24: string): Promise<Aircraft> {
    const found = await this.store.find(source, icao24);
    if (!found) throw new ApiError(404);
    return found;
  }
}
