import { fireEvent, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { Alert } from "@/models/Alert";
import { AlertContext, ScorePoint } from "@/models/Anomaly";
import type { AnomalyService } from "@/services/AnomalyService";
import { renderWithPreferences } from "@/test/preferences";

import AlertDetail, { type AlertDetailProps } from "./AlertDetail";

const TRIGGERED = new Date("2026-11-14T14:02:11Z");

function alert(overrides: { processedAt?: Date | null; episodeEndedAt?: Date | null; observed?: number | null; threshold?: number | null } = {}) {
  return new Alert(
    "A1",
    "R3",
    TRIGGERED,
    "Taux de montée de 42 m/s au-dessus du seuil.",
    "01JC0000000000000000000001",
    "3c6444",
    "AFR1234",
    "Variation importante d'altitude",
    overrides.observed === undefined ? 42 : overrides.observed,
    overrides.threshold === undefined ? 25 : overrides.threshold,
    "m/s",
    "HIGH",
    overrides.episodeEndedAt ?? null,
    overrides.processedAt ?? null,
  );
}

/** Without the AI module: the details do without what it saw. */
const NO_MODULE = { alertContext: vi.fn(() => Promise.reject(new Error("no module"))) } as unknown as AnomalyService;

function show(shown: Alert, props: Partial<AlertDetailProps> = {}, preferences: Record<string, string> = {}) {
  const onClose = vi.fn();
  const onProcess = vi.fn();
  renderWithPreferences(
    <MemoryRouter>
      <AlertDetail alert={shown} onClose={onClose} onProcess={onProcess} anomalies={NO_MODULE} {...props} />
    </MemoryRouter>,
    { preferences },
  );
  return { onClose, onProcess };
}

describe("AlertDetail", () => {
  it("tells the rule, the aircraft, the situation and the message", () => {
    show(alert());

    expect(screen.getByRole("region", { name: "Détail de l'alerte" })).toBeInTheDocument();
    expect(screen.getByText("R3 · Variation d'altitude")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "AFR1234" })).toHaveAttribute("href", "/aircraft/01JC0000000000000000000001");
    expect(screen.getByText("Toujours en cours")).toBeInTheDocument();
    expect(screen.getByText("Taux de montée de 42 m/s au-dessus du seuil.")).toBeInTheDocument();
    expect(screen.getByText("Haute")).toBeInTheDocument();
  });

  it("puts the value observed against the threshold, and shows the drawing of the rule", () => {
    const { container } = renderShown();

    expect(screen.getByText("42 m/s")).toBeInTheDocument();
    expect(screen.getByText("seuil 25 m/s")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Schéma de la règle R3" })).toBeInTheDocument();
    expect(container.querySelector("u")).not.toBeNull();

    function renderShown() {
      return renderWithPreferences(
        <MemoryRouter>
          <AlertDetail alert={alert()} onClose={() => undefined} onProcess={() => undefined} />
        </MemoryRouter>,
      );
    }
  });

  it("shows the values in the unit system chosen", () => {
    show(alert(), {}, { "aerosafe.units": "aeronautical" });

    expect(screen.getByText("8267.7 ft/min")).toBeInTheDocument();
  });

  it("draws no gauge when a value is missing", () => {
    show(alert({ observed: null }));

    expect(document.querySelector("u")).toBeNull();
    expect(screen.getByText("–")).toBeInTheDocument();
  });

  it("draws no gauge when both values are zero", () => {
    show(alert({ observed: 0, threshold: 0 }));

    expect(document.querySelector("u")).toBeNull();
  });

  it("keeps the minus sign of a descent, and compares its size with the threshold", () => {
    const { container } = renderWithPreferences(
      <MemoryRouter>
        <AlertDetail alert={alert({ observed: -42 })} onClose={() => undefined} onProcess={() => undefined} />
      </MemoryRouter>,
    );

    const value = screen.getByText("-42 m/s");
    expect(value.className).toMatch(/over/);
    expect(container.querySelector("u")?.previousElementSibling?.getAttribute("style")).toMatch(/width: 83\.3/);
  });

  it("does not flag a value that stays under its threshold", () => {
    show(alert({ observed: 10 }));

    expect(screen.getByText("10 m/s").className).not.toMatch(/over/);
  });

  it("offers to process an alert that is not, and not twice", () => {
    const { onProcess } = show(alert());

    fireEvent.click(screen.getByRole("button", { name: "Marquer comme traitée" }));

    expect(onProcess).toHaveBeenCalledOnce();
  });

  it("shows when and that an alert was processed", () => {
    show(alert({ processedAt: TRIGGERED, episodeEndedAt: TRIGGERED }));

    expect(screen.queryByRole("button", { name: "Marquer comme traitée" })).not.toBeInTheDocument();
    expect(screen.getAllByText("Traitée").length).toBeGreaterThan(0);
    expect(screen.getByText("Terminée")).toBeInTheDocument();
  });

  it("blocks the button while the alert is being processed", () => {
    show(alert(), { processing: true });

    expect(screen.getByRole("button", { name: "Marquer comme traitée" })).toBeDisabled();
  });

  it("closes, and leads to the aircraft and to the threshold of the rule", () => {
    const { onClose } = show(alert());

    fireEvent.click(screen.getByRole("button", { name: "Fermer le détail" }));

    expect(onClose).toHaveBeenCalledOnce();
    expect(screen.getByRole("link", { name: "Voir l'aéronef" })).toHaveAttribute("href", "/aircraft/01JC0000000000000000000001");
    expect(screen.getByRole("link", { name: "Pas pertinent ? Ajuster le seuil de R3" })).toHaveAttribute("href", "/rules");
  });
});

describe("AlertDetail and the AI module", () => {
  const judged = (verdict: "ERROR" | "REAL" | "UNSURE" | null, probability: number | null) =>
    new Alert("A2", "IA", TRIGGERED, "IA anomaly score", "01JC0000000000000000000001", "3c6444", null, "Anomaly", 99.95, 99.9, "score", "MEDIUM", null, null, verdict, probability);

  it("says when the data behind the alert look wrong", () => {
    show(judged("ERROR", 0.93));

    expect(screen.getByText("Erreur de mesure probable")).toBeInTheDocument();
    expect(screen.getByText(/Probabilité d'erreur de mesure : 93\s?%/)).toBeInTheDocument();
    // A score keeps its decimals against its threshold, and the rule has its name.
    expect(screen.getByText("99.95")).toBeInTheDocument();
    expect(screen.getByText("IA · Anomalie vue par l'IA")).toBeInTheDocument();
  });

  it("says when the data hold together, or when nothing can be said", () => {
    show(judged("REAL", null));

    expect(screen.getByText("Données cohérentes")).toBeInTheDocument();
    expect(screen.queryByText(/Probabilité/)).not.toBeInTheDocument();
  });

  it("shows nothing about an alert the module did not judge", () => {
    show(judged(null, null));

    expect(screen.queryByText("Fiabilité des données")).not.toBeInTheDocument();
  });

  const around = (score: ScorePoint | null, model: "AIRLINER" | "SLOW" | null) =>
    new AlertContext("F1", 99.9, score, model, [
      new ScorePoint(new Date(TRIGGERED.getTime() - 60_000), 98, "HEADING"),
      new ScorePoint(TRIGGERED, 99.95, "HEADING"),
    ]);

  it("tells what the AI saw around its alert, in words, and leads to the flight", async () => {
    const alertContext = vi.fn(async () => around(new ScorePoint(TRIGGERED, 99.95, "HEADING"), "SLOW"));
    show(judged("REAL", null), { anomalies: { alertContext } as unknown as AnomalyService });

    expect(await screen.findByText("Vu par l'IA")).toBeInTheDocument();
    expect(alertContext).toHaveBeenCalledWith("A2");
    expect(screen.getByText("Ce qui sort le plus de l'ordinaire : Cap.")).toBeInTheDocument();
    expect(screen.getByText("Noté par le modèle des avions lents.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Note d'anomalie du vol au fil du temps, au plus 99,95/ })).toBeInTheDocument();
    expect(
      screen.getByText("La note de l'IA a atteint 99.95, au-dessus du seuil de 99.9. Ce qui sort le plus de l'ordinaire : Cap."),
    ).toBeInTheDocument();
    expect(screen.queryByText("IA anomaly score")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Voir le vol" })).toHaveAttribute("href", "/flights/F1");
  });

  it("gives the score of the AI at the moment of an alert of another rule", async () => {
    show(alert(), { anomalies: { alertContext: async () => around(new ScorePoint(TRIGGERED, 42, "SPEED"), "AIRLINER") } as unknown as AnomalyService });

    expect(await screen.findByText("Note de l'IA à ce moment : 42 (Vitesse).")).toBeInTheDocument();
    expect(screen.getByText("Noté par le modèle des avions de ligne.")).toBeInTheDocument();
    // Its own message and its gauge stay.
    expect(screen.getByText("Taux de montée de 42 m/s au-dessus du seuil.")).toBeInTheDocument();
  });

  it("says when the AI did not score the aircraft at that moment", async () => {
    show(alert(), { anomalies: { alertContext: async () => around(null, null) } as unknown as AnomalyService });

    expect(await screen.findByText("L'IA n'a pas noté l'aéronef au moment de l'alerte.")).toBeInTheDocument();
  });
});
