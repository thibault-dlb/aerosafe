import { afterEach, describe, expect, it, vi } from "vitest";

import type { ComparisonJson } from "@/models/Anomaly";
import type { ApiClient } from "@/services/ApiClient";
import { DataModeService } from "@/services/DataModeService";
import { PreferenceStore } from "@/services/PreferenceStore";

import { AnomalyService } from "./AnomalyService";

const COMPARISON: ComparisonJson = {
  start: "2022-08-10T00:00:00Z",
  end: "2022-08-11T00:00:00Z",
  threshold: 99.9,
  scored_windows: 1200,
  scored_aircraft: 40,
  rules: [{ rule_code: "R3", alerts: 3, probable_errors: 2, real: 1, unsure: 0 }],
  overlap: { tolerance_seconds: 120, both: 2, ai_only: 5, rules_only: 1, rules_only_errors: 1 },
  histogram: [{ lower: 0, upper: 50, count: 600 }],
  top: [{ aircraft_id: "A", icao24: "3c6444", flight_id: "F", at: "2022-08-10T12:00:00Z", score: 99.99, factor: "HEADING" }],
};

function service(answer: unknown) {
  const client = { get: vi.fn(async () => answer) };
  // Without browser storage, the source chosen by a test cannot reach the next one.
  const modes = new DataModeService(new PreferenceStore(null));
  return { get: client.get, modes, anomalies: new AnomalyService(client as unknown as ApiClient, modes) };
}

afterEach(() => {
  DataModeService.reset();
});

describe("AnomalyService", () => {
  it("asks for the comparison of the last hours of the source shown", async () => {
    const { get, modes, anomalies } = service(COMPARISON);
    modes.set("replay");

    const comparison = await anomalies.comparison(24);

    expect(get).toHaveBeenCalledWith("/v1/anomalies/comparison?hours=24&source=replay");
    expect(comparison.aiAlerts).toBe(7);
    expect(comparison.rulesOnlyErrors).toBe(1);
    expect(comparison.top[0].at).toEqual(new Date("2022-08-10T12:00:00Z"));
  });

  it("reads the scores of a flight", async () => {
    const { get, anomalies } = service({ flight_id: "F", threshold: 99.9, items: [{ at: "2022-08-10T12:00:00Z", score: 12, factor: "SPEED" }] });

    const scores = await anomalies.flightScores("F");

    expect(get).toHaveBeenCalledWith("/v1/anomalies/scores?flight=F&source=adsbfi");
    expect(scores.threshold).toBe(99.9);
    expect(scores.points[0].score).toBe(12);
  });

  it("reads what the module saw around an alert", async () => {
    const point = { at: "2022-08-10T12:00:00Z", score: 99.95, factor: "HEADING" };
    const { get, anomalies } = service({ alert_id: "A/1", flight_id: "F", threshold: 99.9, score: point, model: "SLOW", items: [point] });

    const context = await anomalies.alertContext("A/1");

    expect(get).toHaveBeenCalledWith("/v1/anomalies/alerts/A%2F1?source=adsbfi");
    expect(context.flightId).toBe("F");
    expect(context.model).toBe("SLOW");
    expect(context.score?.at).toEqual(new Date(point.at));
    expect(context.points).toHaveLength(1);
  });

  it("reads the opinion on the data of the most unusual flights", async () => {
    const top = { aircraft_id: "A", icao24: "abc", flight_id: "F", at: "2022-08-10T12:00:00Z", score: 100, factor: "SPEED" };
    const { anomalies } = service({ ...COMPARISON, top: [{ ...top, verdict: "ERROR" }], top_consistent: [{ ...top, registration: "G-BTGO", aircraft_type: "P28A", verdict: "REAL" }] });

    const comparison = await anomalies.comparison(24);

    expect(comparison.top[0].verdict).toBe("ERROR");
    expect(comparison.top[0].aircraftName).toBe("abc");
    expect(comparison.topConsistent[0].aircraftName).toBe("G-BTGO");
    expect(comparison.topConsistent[0].aircraftType).toBe("P28A");
  });

  it("describes the model, or says there is none", async () => {
    const model = { version: "v1", algorithm: "a", data_from: "2022-01-01T00:00:00Z", data_to: "2022-12-31T00:00:00Z", windows: 10, metrics: {} };
    const loaded = await service({ available: true, model, slow_model: { ...model, version: "v1-slow" }, verdict_metrics: { decided: 0.9 }, threshold: 99.9, rule_active: true }).anomalies.status();
    const none = await service({ available: false, model: null, verdict_metrics: null, threshold: null, rule_active: false }).anomalies.status();

    expect(loaded.model?.dataFrom.getUTCFullYear()).toBe(2022);
    expect(loaded.slowModel?.version).toBe("v1-slow");
    expect(none.slowModel).toBeNull();
    expect(loaded.verdictMetrics?.decided).toBe(0.9);
    expect(none.model).toBeNull();
  });
});
