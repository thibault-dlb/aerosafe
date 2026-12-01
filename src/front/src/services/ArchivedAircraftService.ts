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
    return ArchiveSearch.run(await this.store.latest(source), search, this.clock());
  }

  override async get(aircraftId: string): Promise<Aircraft> {
    const source = await this.archive();
    if (!source) return super.get(aircraftId);
    return this.known(source, aircraftId);
  }

  override async observations(aircraftId: string, period: ObservationPeriod = {}): Promise<Observation[]> {
    const source = await this.archive();
    if (!source) return super.observations(aircraftId, period);
    return this.store.observations(source, aircraftId, period);
  }

  override async flights(aircraftId: string): Promise<Flight[]> {
    const source = await this.archive();
    if (!source) return super.flights(aircraftId);
    const aircraft = await this.known(source, aircraftId);
    return TrackFlights.summaries(aircraft, await this.store.observations(source, aircraftId, { limit: FlightHistory.LIMIT }), this.clock());
  }

  override async flight(flightId: string): Promise<FlightDetail> {
    const source = await this.archive();
    if (!source) return super.flight(flightId);
    const parsed = TrackFlights.parse(flightId);
    if (!parsed) throw new ApiError(404);
    const aircraft = await this.known(source, parsed.icao24);
    const flights = TrackFlights.split(await this.store.observations(source, parsed.icao24, { limit: FlightHistory.LIMIT }));
    const found = flights.find((observations) => observations[0].lastContactAt.getTime() === parsed.startedAt);
    if (!found) throw new ApiError(404);
    return TrackFlights.detail(aircraft, found, this.clock());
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
