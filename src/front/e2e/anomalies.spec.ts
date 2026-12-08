import { expect, test } from "@playwright/test";

import { emptyData, openSession } from "./session";

const STATUS = {
  available: true,
  model: {
    version: "2026-12-07-10x30",
    algorithm: "mean of two detectors",
    data_from: "2022-01-01T00:00:00Z",
    data_to: "2022-12-31T00:00:00Z",
    windows: 1500000,
    metrics: { detection: [{ kind: "turn", amount: 4, seconds: 60, model: 0.97, rules_r3_r5: 0 }] },
  },
  slow_model: null,
  verdict_metrics: null,
  threshold: 99.9,
  rule_active: true,
};

const COMPARISON = {
  start: "2026-11-30T12:00:00Z",
  end: "2026-12-01T12:00:00Z",
  threshold: 99.9,
  scored_windows: 1000,
  scored_aircraft: 40,
  rules: [{ rule_code: "IA", alerts: 7, probable_errors: 1, real: 5, unsure: 1 }],
  overlap: { tolerance_seconds: 120, both: 2, ai_only: 5, rules_only: 1, rules_only_errors: 1 },
  histogram: [{ lower: 0, upper: 50, count: 1000 }],
  top: [
    { aircraft_id: "A1", icao24: "3c6444", flight_id: "F1", at: "2026-12-01T11:00:00Z", score: 99.99, factor: "HEADING", verdict: "ERROR" },
    { aircraft_id: "A2", icao24: "406b1d", registration: "G-BTGO", aircraft_type: "P28A", flight_id: "F2", at: "2026-12-01T10:00:00Z", score: 99.98, factor: "SPEED", verdict: "REAL" },
  ],
  top_consistent: [
    { aircraft_id: "A2", icao24: "406b1d", registration: "G-BTGO", aircraft_type: "P28A", flight_id: "F2", at: "2026-12-01T10:00:00Z", score: 99.98, factor: "SPEED", verdict: "REAL" },
  ],
};

test("a Supervisor compares the rules and the model over a period", async ({ page }) => {
  await openSession(page, "SUPERVISOR");
  await emptyData(page);
  const asked: string[] = [];
  await page.route("**/api/v1/anomalies/model", (route) => route.fulfill({ json: STATUS }));
  await page.route("**/api/v1/anomalies/comparison**", (route) => {
    asked.push(new URL(route.request().url()).searchParams.get("hours") ?? "");
    return route.fulfill({ json: COMPARISON });
  });

  await page.goto("/dashboard");
  await page.getByRole("navigation").getByRole("link", { name: "Anomalies" }).click();

  await expect(page.getByRole("heading", { level: 1, name: "Règles et IA" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Voir le vol de 3c6444" })).toHaveAttribute("href", "/flights/F1");
  await expect(page.getByRole("region", { name: "Le modèle" })).toContainText("Virage à 4 °/s pendant 60 s");

  // The opinion of the module on the data, and the flights whose data hold together.
  const top = page.getByRole("region", { name: "Vols les plus inhabituels" });
  await expect(top.getByRole("row", { name: /3c6444/ })).toContainText("Erreur de mesure probable");
  await top.getByRole("button", { name: "Données cohérentes seulement" }).click();
  await expect(top.getByRole("link", { name: "Voir le vol de 3c6444" })).toHaveCount(0);
  await expect(top.getByRole("link", { name: "Voir le vol de G-BTGO" })).toHaveAttribute("href", "/flights/F2");

  await page.getByRole("button", { name: "1 h", exact: true }).click();
  await expect.poll(() => asked.at(-1)).toBe("1");
});

test("a User has no entry for it", async ({ page }) => {
  await openSession(page, "USER");
  await emptyData(page);

  await page.goto("/dashboard");

  await expect(page.getByRole("navigation").getByRole("link", { name: "Aéronefs" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Anomalies" })).toHaveCount(0);
});
