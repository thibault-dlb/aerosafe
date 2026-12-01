import type { Aircraft, Observation } from "@/models/Aircraft";
import { Flight, FlightDetail, FlightStatistics, TrajectoryGap } from "@/models/Flight";
import { FlightHistory } from "@/services/FlightHistory";

const EARTH_RADIUS_KM = 6371.0088;

/**
 * The flights of an aircraft as the reports kept in the browser let them be told: the base is not there to
 * say where one ends and the next begins, so reports that follow each other closely are one flight, as
 * the history of a followed aircraft already reads them.
 */
export class TrackFlights {
  /** Two reports further apart than this are not the same flight. */
  static readonly FLIGHT_GAP_MS = FlightHistory.GAP_MS;
  /** Two reports of one flight further apart than this leave a segment of the trajectory missing. */
  static readonly MISSING_MS = 2 * 60 * 1000;

  /** The reports cut into flights, in time order. */
  static split(observations: Observation[]): Observation[][] {
    const flights: Observation[][] = [];
    for (const observation of observations) {
      const current = flights.at(-1);
      const last = current?.at(-1);
      if (current && last && observation.lastContactAt.getTime() - last.lastContactAt.getTime() <= TrackFlights.FLIGHT_GAP_MS) {
        current.push(observation);
      } else {
        flights.push([observation]);
      }
    }
    return flights;
  }

  /** The identifier of a flight: its aircraft and the time of its first report. */
  static id(icao24: string, startedAt: number): string {
    return `${icao24}@${startedAt}`;
  }

  /** The aircraft and the start of a flight identifier, or null when it is not one of these. */
  static parse(id: string): { icao24: string; startedAt: number } | null {
    const match = /^([0-9a-f]{6})@(\d+)$/.exec(id);
    return match ? { icao24: match[1], startedAt: Number(match[2]) } : null;
  }

  /** The flights of an aircraft, the latest first. A flight whose last report is recent is in progress. */
  static summaries(aircraft: Aircraft, observations: Observation[], now: number): Flight[] {
    return TrackFlights.split(observations)
      .map((flight) => TrackFlights.summary(aircraft, flight, now))
      .reverse();
  }

  /** One flight with its trajectory, its missing segments and its figures. */
  static detail(aircraft: Aircraft, observations: Observation[], now: number): FlightDetail {
    const trajectory = observations.filter((observation) => observation.hasPosition);
    return new FlightDetail(TrackFlights.summary(aircraft, observations, now), trajectory, TrackFlights.gaps(trajectory), TrackFlights.statistics(trajectory));
  }

  private static summary(aircraft: Aircraft, flight: Observation[], now: number): Flight {
    const first = flight[0].lastContactAt;
    const last = flight[flight.length - 1].lastContactAt;
    const inProgress = now - last.getTime() <= TrackFlights.MISSING_MS;
    return new Flight(TrackFlights.id(aircraft.icao24, first.getTime()), aircraft.id, aircraft.icao24, aircraft.registration, null, first, inProgress ? null : last, null, null);
  }

  private static gaps(trajectory: Observation[]): TrajectoryGap[] {
    const gaps: TrajectoryGap[] = [];
    for (let index = 1; index < trajectory.length; index++) {
      const start = trajectory[index - 1].lastContactAt;
      const end = trajectory[index].lastContactAt;
      if (end.getTime() - start.getTime() > TrackFlights.MISSING_MS) gaps.push(new TrajectoryGap(start, end, (end.getTime() - start.getTime()) / 1000));
    }
    return gaps;
  }

  private static statistics(trajectory: Observation[]): FlightStatistics {
    const altitudes = trajectory.map((point) => point.altitude).filter((value): value is number => value !== null);
    const speeds = trajectory.map((point) => point.speed).filter((value): value is number => value !== null);
    const first = trajectory[0]?.lastContactAt.getTime() ?? 0;
    const last = trajectory.at(-1)?.lastContactAt.getTime() ?? 0;
    let distance = 0;
    for (let index = 1; index < trajectory.length; index++) distance += TrackFlights.distanceKm(trajectory[index - 1], trajectory[index]);
    const mean = (values: number[]) => (values.length === 0 ? null : values.reduce((sum, value) => sum + value, 0) / values.length);
    return new FlightStatistics(
      trajectory.length,
      (last - first) / 1000,
      distance,
      mean(altitudes),
      altitudes.length === 0 ? null : Math.max(...altitudes),
      mean(speeds),
      speeds.length === 0 ? null : Math.max(...speeds),
    );
  }

  /** The great-circle distance between two reports, in kilometres. */
  private static distanceKm(from: Observation, to: Observation): number {
    const radians = (degrees: number) => (degrees * Math.PI) / 180;
    const [lat1, lat2] = [radians(from.latitude as number), radians(to.latitude as number)];
    const half = Math.sin((lat2 - lat1) / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(radians((to.longitude as number) - (from.longitude as number)) / 2) ** 2;
    return 2 * EARTH_RADIUS_KM * Math.asin(Math.sqrt(half));
  }
}
