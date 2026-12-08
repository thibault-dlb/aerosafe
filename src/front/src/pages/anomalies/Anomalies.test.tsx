import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Anomaly, AnomalyStatus, Comparison, DetectionModel } from "@/models/Anomaly";
import { ApiError } from "@/services/ApiClient";
import type { AnomalyService } from "@/services/AnomalyService";
import { renderInApp } from "@/test/app";
import { fakeSession } from "@/test/auth";

import Anomalies from "./Anomalies";

const T0 = new Date("2026-12-01T12:00:00Z");

const MODEL = new DetectionModel("2026-12-07-10x30", "mean of two detectors", new Date("2022-01-01T00:00:00Z"), new Date("2022-12-31T00:00:00Z"), 1500000, {
  false_alarms_per_hour: { model: 0.058, rules_r3_r5: 0.058 },
  mean_detection: { model: 0.5, rules_r3_r5: 0.2 },
  detection: [{ kind: "turn", amount: 4, seconds: 60, model: 0.97, rules_r3_r5: 0 }],
});

const SLOW = new DetectionModel("2026-12-08-slow-10x30", "mean of probabilistic forecaster 6 + robust z-score, slow aircraft", new Date("2026-12-07T00:00:00Z"), new Date("2026-12-08T00:00:00Z"), 120000, {
  mean_detection: { model: 0.34, rules_r3_r5: 0.29 },
  detection: [{ kind: "descent", amount: 10, seconds: 30, model: 0.6, rules_r3_r5: 0.4 }],
  windows_above: 0.0005,
  windows_above_with_the_airliner_model: 0.21,
});

const STATUS = new AnomalyStatus(
  true,
  MODEL,
  { decided: 0.9, accuracy_when_decided: 0.99, slow_aircraft: { decided: 0.85, accuracy_when_decided: 0.97 } },
  99.9,
  true,
  SLOW,
);

const COMPARISON = new Comparison(
  new Date(T0.getTime() - 86400_000),
  T0,
  99.9,
  1000,
  40,
  [
    { rule_code: "R1", alerts: 4, probable_errors: 0, real: 0, unsure: 0 },
    { rule_code: "R3", alerts: 3, probable_errors: 2, real: 1, unsure: 0 },
    { rule_code: "IA", alerts: 7, probable_errors: 1, real: 5, unsure: 1 },
  ],
  120,
  2,
  5,
  1,
  1,
  [
    { lower: 0, upper: 50, count: 900 },
    { lower: 99.9, upper: 100, count: 100 },
  ],
  [
    new Anomaly("A1", "3c6444", "F1", T0, 99.995, "HEADING", null, null, "ERROR"),
    new Anomaly("A2", "406b1d", "F2", T0, 99.99, "SPEED", "G-BTGO", "P28A", "REAL"),
  ],
  [new Anomaly("A2", "406b1d", "F2", T0, 99.99, "SPEED", "G-BTGO", "P28A", "REAL")],
);

const EMPTY = new Comparison(COMPARISON.start, T0, 99.9, 0, 0, [], 120, 0, 0, 0, 0, [], []);

function renderPage(status: () => Promise<AnomalyStatus> = async () => STATUS, comparison: (hours: number) => Promise<Comparison> = async () => COMPARISON) {
  const service = { status: vi.fn(status), comparison: vi.fn(comparison) };
  renderInApp(<Anomalies service={service as unknown as AnomalyService} />, { session: fakeSession("authenticated", "SUPERVISOR") });
  return service;
}

describe("Anomalies", () => {
  it("compares the rules and the model over the last 24 hours", async () => {
    const service = renderPage();

    const flight = await screen.findByRole("link", { name: "Voir le vol de 3c6444" });
    expect(flight).toHaveAttribute("href", "/flights/F1");
    expect(service.comparison).toHaveBeenCalledWith(24);
    expect(screen.getByText("Vues par l'IA seule").closest("dl")).toHaveTextContent("5");
    expect(screen.getByText("dont 1 sur une erreur de mesure probable")).toBeInTheDocument();
    const rules = screen.getByRole("region", { name: "Alertes par règle" });
    expect(within(rules).getByRole("row", { name: /R3 · Variation d'altitude 3 1 2 0/ })).toBeInTheDocument();
    // The module gives no opinion on a delay rule.
    expect(within(rules).getByRole("row", { name: /R1 · Contact perdu 4 sans avis – – –/ })).toBeInTheDocument();
    expect(screen.getByText("au-dessus du seuil")).toBeInTheDocument();
  });

  it("describes the model and what it detects", async () => {
    renderPage();

    const model = await screen.findByRole("region", { name: "Le modèle" });
    expect(within(model).getByRole("row", { name: /Virage à 4 °\/s pendant 60 s 97\s?% 0\s?%/ })).toBeInTheDocument();
    // A method it cannot put in words is shown as it is.
    expect(model).toHaveTextContent("mean of two detectors");
    expect(model).toHaveTextContent(/se prononce dans 90\s?% des cas/);

    // The slow aircraft: the same card, with their own figures.
    fireEvent.click(within(model).getByRole("button", { name: "Avions lents" }));
    expect(within(model).getByRole("button", { name: "Avions lents" })).toHaveAttribute("aria-pressed", "true");
    expect(model).toHaveTextContent(/Moyenne de : un réseau de neurones qui prévoit les 60 dernières secondes ; l'écart de statistiques simples/);
    expect(model).toHaveTextContent(/0,05\s?%, contre 21\s?% avec le modèle des avions de ligne/);
    expect(within(model).getByRole("row", { name: /Moyenne 34\s?% 29\s?%/ })).toBeInTheDocument();
    expect(model).toHaveTextContent(/se prononce dans 85\s?% des cas/);
  });

  it("says what the module thinks of the data of the most unusual flights", async () => {
    renderPage();

    const top = await screen.findByRole("region", { name: "Vols les plus inhabituels" });
    expect(within(top).getByRole("row", { name: /3c6444 .* Erreur de mesure probable/ })).toBeInTheDocument();
    expect(within(top).getByRole("row", { name: /G-BTGO P28A .* Données cohérentes/ })).toBeInTheDocument();

    fireEvent.click(within(top).getByRole("button", { name: "Données cohérentes seulement" }));
    expect(within(top).queryByRole("link", { name: "Voir le vol de 3c6444" })).not.toBeInTheDocument();
    expect(within(top).getByRole("link", { name: "Voir le vol de G-BTGO" })).toHaveAttribute("href", "/flights/F2");
  });

  it("asks again for another period or on demand", async () => {
    const service = renderPage();
    await screen.findByRole("link", { name: "Voir le vol de 3c6444" });

    fireEvent.click(screen.getByRole("button", { name: "7 jours" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Actualiser" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Actualiser" }));

    expect(service.comparison.mock.calls.map(([hours]) => hours)).toEqual([24, 168, 168]);
  });

  it("says when there is nothing to compare and no model", async () => {
    renderPage(
      async () => new AnomalyStatus(false, null, null, 99.9, true),
      async () => EMPTY,
    );

    expect(await screen.findByText("Rien à comparer sur cette période")).toBeInTheDocument();
    expect(screen.getByText(/Aucun modèle entraîné n'est chargé/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Le modèle" })).not.toBeInTheDocument();
  });

  it("says when the rule is off", async () => {
    renderPage(async () => new AnomalyStatus(true, MODEL, null, 99.9, false));

    expect(await screen.findByText(/La règle IA est désactivée/)).toBeInTheDocument();
  });

  it("shows why the comparison failed", async () => {
    renderPage(
      () => Promise.reject(new ApiError(403)),
      () => Promise.reject(new ApiError(403)),
    );

    expect(await screen.findByText("Seuls les Superviseurs peuvent voir cette page.")).toBeInTheDocument();
  });
});
