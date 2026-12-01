import type { Aircraft } from "@/models/Aircraft";
import type { AircraftSearch } from "@/services/AircraftService";

/**
 * The aircraft search (UC-01) run on the aircraft the browser has recorded, with the same criteria as the
 * API: the start of the ICAO24 address, a part of the registration or of the airline, the area of the
 * latest position, and the aircraft heard in the last seconds.
 */
export class ArchiveSearch {
  /** The most the API gives when no limit is asked. */
  static readonly DEFAULT_LIMIT = 50;

  /** The aircraft that match every criterion given, the most recently heard first. */
  static run(aircraft: Aircraft[], search: AircraftSearch, now: number): Aircraft[] {
    const icao24 = search.icao24?.toLowerCase();
    const registration = search.registration?.toLowerCase();
    const airline = search.airline?.toLowerCase();
    const area = search.area;
    const heardSince = search.heardWithinSeconds === undefined ? null : now - search.heardWithinSeconds * 1000;
    return aircraft
      .filter((item) => {
        if (icao24 && !item.icao24.startsWith(icao24)) return false;
        if (registration && !item.registration?.toLowerCase().includes(registration)) return false;
        if (airline && !item.airline?.toLowerCase().includes(airline)) return false;
        if (area) {
          if (item.latitude === null || item.longitude === null) return false;
          if (item.latitude < area.south || item.latitude > area.north) return false;
          if (item.longitude < area.west || item.longitude > area.east) return false;
        }
        if (heardSince !== null && (item.lastContactAt === null || item.lastContactAt.getTime() < heardSince)) return false;
        return true;
      })
      .sort((a, b) => (b.lastContactAt?.getTime() ?? 0) - (a.lastContactAt?.getTime() ?? 0) || a.icao24.localeCompare(b.icao24))
      .slice(0, search.limit ?? ArchiveSearch.DEFAULT_LIMIT);
  }
}
