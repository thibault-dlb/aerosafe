import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ScorePoint } from "@/models/Anomaly";
import { renderWithPreferences } from "@/test/preferences";

import ScoreChart from "./ScoreChart";

const T0 = Date.parse("2026-12-01T12:00:00Z");
const at = (seconds: number, score: number) => new ScorePoint(new Date(T0 + seconds * 1000), score, "HEADING");

describe("ScoreChart", () => {
  it("marks the threshold and lists the moments above it", () => {
    renderWithPreferences(<ScoreChart points={[at(0, 20), at(30, 99.95), at(60, 50)]} threshold={99.9} />);

    expect(screen.getByRole("img", { name: "Note d'anomalie du vol au fil du temps, au plus 99,95" })).toBeInTheDocument();
    expect(screen.getByText("seuil 99,9")).toBeInTheDocument();
    expect(screen.getByText("Instants au-dessus du seuil (1)")).toBeInTheDocument();
    expect(screen.getByRole("listitem")).toHaveTextContent("note 99,95 · Cap");
  });

  it("reads the score under the pointer", () => {
    renderWithPreferences(<ScoreChart points={[at(0, 20), at(600, 40)]} threshold={null} />);
    const chart = screen.getByRole("img");
    vi.spyOn(chart, "getBoundingClientRect").mockReturnValue({ left: 0, width: 840 } as DOMRect);

    fireEvent.pointerMove(chart, { clientX: 830 });
    expect(screen.getByText(/note 40 · Cap/)).toBeInTheDocument();
    fireEvent.pointerLeave(chart);
    expect(screen.queryByText(/note 40 · Cap/)).not.toBeInTheDocument();
    expect(screen.queryByText(/seuil/)).not.toBeInTheDocument();
  });
});
