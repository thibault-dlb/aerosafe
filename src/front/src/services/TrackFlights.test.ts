import { describe, expect, it } from "vitest";

import { Aircraft, Observation } from "@/models/Aircraft";

import { TrackFlights } from "./TrackFlights";

const T0 = Date.UTC(2026, 11, 1, 10);
const MINUTE = 60_000;
const AIRCRAFT = new Aircraft("3c6444", "3c6444", "F-GKXA", null, null, new Date(T0), 48.8, 2.3);

function report(minutes: number, lat = 48 + minutes / 1000, altitude: number | null = 9000, speed: number | null = 230, lon: number | null = 2) {
  const at = new Date(T0 + minutes * MINUTE);
  return new Observation(at, null, lon === null ? null : lat, lon, altitude, speed, 90, false, null);
}

describe("TrackFlights", () => {
  describe("split", () => {
    it("keeps the reports that follow each other closely in one flight", () => {
      const flights = TrackFlights.split([report(0), report(10), report(35)]);

      expect(flights).toHaveLength(1);
      expect(flights[0]).toHaveLength(3);
    });

    it("starts another flight after a silence of more than half an hour", () => {
      const flights = TrackFlights.split([report(0), report(5), report(36), report(40)]);

      expect(flights.map((flight) => flight.length)).toEqual([2, 2]);
    });

    it("has no flight for no report", () => {
      expect(TrackFlights.split([])).toEqual([]);
    });
  });

  describe("identifiers", () => {
    it("names a flight by its aircraft and the time of its first report, and reads the name back", () => {
      const id = TrackFlights.id("3c6444", T0);

      expect(id).toBe(`3c6444@${T0}`);
      expect(TrackFlights.parse(id)).toEqual({ icao24: "3c6444", startedAt: T0 });
    });

    it("does not take for a flight what is not one", () => {
      expect(TrackFlights.parse("01JC0000000000000000000F01")).toBeNull();
      expect(TrackFlights.parse("3c64@12")).toBeNull();
      expect(TrackFlights.parse("3c6444@")).toBeNull();
    });
  });

  describe("summaries", () => {
    it("lists the flights, the latest first, the one still being heard in progress", () => {
      const observations = [report(0), report(5), report(100), report(104)];

      const flights = TrackFlights.summaries(AIRCRAFT, observations, T0 + 105 * MINUTE);

      expect(flights.map((flight) => flight.startedAt.getTime())).toEqual([T0 + 100 * MINUTE, T0]);
      expect(flights[0].inProgress).toBe(true);
      expect(flights[1].inProgress).toBe(false);
      expect(flights[1].endedAt?.getTime()).toBe(T0 + 5 * MINUTE);
      expect(flights[0].id).toBe(`3c6444@${T0 + 100 * MINUTE}`);
      expect(flights[0].aircraftId).toBe("3c6444");
      expect(flights[0].registration).toBe("F-GKXA");
      expect(flights[0].origin).toBeNull();
    });

    it("has no flight for an aircraft nothing was recorded of", () => {
      expect(TrackFlights.summaries(AIRCRAFT, [], T0)).toEqual([]);
    });
  });

  describe("detail", () => {
    it("gives the trajectory, without the reports that have no position", () => {
      const detail = TrackFlights.detail(AIRCRAFT, [report(0), report(1, 48, 9000, 230, null), report(2)], T0 + 3 * MINUTE);

      expect(detail.trajectory).toHaveLength(2);
      expect(detail.id).toBe(`3c6444@${T0}`);
    });

    it("marks as missing a segment of more than two minutes, and gives the trajectory in parts around it", () => {
      const detail = TrackFlights.detail(AIRCRAFT, [report(0), report(1), report(10), report(11)], T0 + 20 * MINUTE);

      expect(detail.isPartial).toBe(true);
      expect(detail.gaps).toHaveLength(1);
      expect(detail.gaps[0].durationSeconds).toBe(9 * 60);
      expect(detail.segments().map((segment) => segment.length)).toEqual([2, 2]);
    });

    it("has no missing segment when the reports follow each other closely", () => {
      const detail = TrackFlights.detail(AIRCRAFT, [report(0), report(1), report(2)], T0 + 3 * MINUTE);

      expect(detail.isPartial).toBe(false);
    });

    it("gives the figures of the flight: how many reports, how long, how far, altitudes and speeds", () => {
      // Two points a degree of latitude apart: about 111 km.
      const detail = TrackFlights.detail(AIRCRAFT, [report(0, 48, 3000, 200), report(10, 49, 9000, 260)], T0 + 20 * MINUTE);

      const { statistics } = detail;
      expect(statistics.observationCount).toBe(2);
      expect(statistics.durationSeconds).toBe(600);
      expect(statistics.distanceKm).toBeCloseTo(111.2, 0);
      expect(statistics.meanAltitude).toBe(6000);
      expect(statistics.maxAltitude).toBe(9000);
      expect(statistics.meanSpeed).toBe(230);
      expect(statistics.maxSpeed).toBe(260);
    });

    it("has no mean or maximum for a flight whose reports carry no altitude or speed", () => {
      const detail = TrackFlights.detail(AIRCRAFT, [report(0, 48, null, null), report(1, 48.1, null, null)], T0 + 2 * MINUTE);

      expect(detail.statistics.meanAltitude).toBeNull();
      expect(detail.statistics.maxAltitude).toBeNull();
      expect(detail.statistics.meanSpeed).toBeNull();
      expect(detail.statistics.maxSpeed).toBeNull();
    });

    it("gives zero figures for reports that have no position at all", () => {
      const detail = TrackFlights.detail(AIRCRAFT, [report(0, 48, 9000, 230, null)], T0 + MINUTE);

      expect(detail.trajectory).toEqual([]);
      expect(detail.statistics.observationCount).toBe(0);
      expect(detail.statistics.distanceKm).toBe(0);
    });
  });
});
