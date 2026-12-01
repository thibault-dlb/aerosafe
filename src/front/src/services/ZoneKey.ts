import type { Zone, ZoneArea } from "@/services/Basemap";

/**
 * A text that says what a zone covers, so two zones with the same content give the same text.
 * The API answers with new objects on each reading: comparing them by reference would see a change
 * on every refresh, and the map would be framed again under the hands of the user.
 */
export class ZoneKey {
  static of(zone: Zone | ZoneArea): string {
    if (zone === null) return "none";
    if (zone === "outline") return "outline";
    if ("radiusKm" in zone) return `circle:${zone.latitude},${zone.longitude},${zone.radiusKm}`;
    return `area:${zone.south},${zone.west},${zone.north},${zone.east}`;
  }
}
