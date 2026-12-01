import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { Aircraft } from "@/models/Aircraft";
import { Alert } from "@/models/Alert";
import { CollectionRun, CollectionSummary, Dashboard as DashboardData, DashboardStatistics, StatisticsSlice } from "@/models/Dashboard";
import { ApiError } from "@/services/ApiClient";
import type { AircraftService } from "@/services/AircraftService";
import type { AlertService } from "@/services/AlertService";
import { AlertsPanelPreference } from "@/services/AlertsPanelPreference";
import { PreferenceStore } from "@/services/PreferenceStore";
import type { CollectionService } from "@/services/CollectionService";
import type { DashboardService } from "@/services/DashboardService";
import { MemoryTrackStore } from "@/services/MemoryTrackStore";
import type { TrackStore } from "@/services/TrackStore";
import { renderInApp } from "@/test/app";
import { fakeSession } from "@/test/auth";

import Dashboard from "./Dashboard";

const T0 = new Date("2026-11-14T10:00:00Z");
const ALERT = new Alert("01A", "R1", T0, "R1 delay", "01AIRCRAFT", "3c6444", null, "Délai", 420, 300, "s", "HIGH");
const AIRCRAFT = new Aircraft("01AIRCRAFT", "3c6444", "F-GKXA", null, null, T0, 48.8, 2.3, 9000, 90, false);
const COLLECTION = new CollectionSummary(true, false, false, T0, 3900, [new CollectionRun(T0, "SUCCESS")]);
const DASHBOARD = new DashboardData(4, 9, 17, [ALERT], COLLECTION, [ALERT]);
const STATISTICS = new DashboardStatistics("24h", "hour", 3, [new StatisticsSlice(T0, 3, { R1: 3 })]);

function services(overrides: Partial<Record<"load" | "statistics" | "trackedAircraft" | "flightOf", unknown>> = {}) {
  return {
    flightOf: vi.fn().mockResolvedValue([
      { at: T0.getTime() - 600_000, lat: 48.7, lon: 2.1, altitude: 8000 },
      { at: T0.getTime(), lat: 48.8, lon: 2.3, altitude: 9000 },
    ]),
    load: vi.fn().mockResolvedValue(DASHBOARD),
    statistics: vi.fn().mockResolvedValue(STATISTICS),
    trackedAircraft: vi.fn().mockResolvedValue([AIRCRAFT]),
    ...overrides,
  } as unknown as DashboardService;
}

/** A panel preference that remembers in memory only, so a test never reads what another one chose. */
function memoryPanelPreference(): AlertsPanelPreference {
  const values = new Map<string, string>();
  return new AlertsPanelPreference(
    new PreferenceStore({
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => void values.set(key, value),
    }),
  );
}

function renderDashboard(
  role: string,
  service: DashboardService = services(),
  extra: { alerts?: AlertService; collection?: CollectionService; panel?: AlertsPanelPreference; store?: TrackStore } = {},
) {
  renderInApp(
    <Dashboard
      service={service}
      alertService={extra.alerts}
      collectionService={extra.collection}
      trackStore={extra.store ?? new MemoryTrackStore()}
      alertsPanelPreference={extra.panel ?? memoryPanelPreference()}
    />,
    { session: fakeSession("authenticated", role) },
  );
  return service;
}

/** Shows where the router is, so a test can see a page send the visitor elsewhere. */
function Where() {
  const { pathname, search } = useLocation();
  return <p data-testid="where">{pathname + search}</p>;
}

function renderWithLocation(role: string, service: DashboardService = services(), aircraftService?: AircraftService) {
  renderInApp(
    <>
      <Dashboard service={service} aircraftService={aircraftService} alertsPanelPreference={memoryPanelPreference()} />
      <Where />
    </>,
    { session: fakeSession("authenticated", role) },
  );
}

const CENTRE = "Centrer la carte sur 3c6444 (alerte R1)";
const OPEN = "Ouvrir l'alerte R1 de 3c6444 dans les alertes";

describe("Dashboard", () => {
  it("shows the figures, the active alerts, the chart and the collection", async () => {
    renderDashboard("USER");

    expect(await screen.findByRole("heading", { level: 1, name: "Tableau de bord" })).toBeInTheDocument();
    expect(await screen.findByText("Aéronefs suivis")).toBeInTheDocument();
    expect(screen.getByText("À traiter")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Alertes actives" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Alertes par règle" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Collecte OpenSky" })).toBeInTheDocument();
  });

  it("is read only for a User: no processing, no link, no control", async () => {
    renderDashboard("USER");

    await screen.findByRole("region", { name: "Alertes actives" });
    expect(screen.queryByRole("button", { name: /Marquer l'alerte R1/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /alertes actives/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Mettre en pause" })).not.toBeInTheDocument();
  });

  it("lets a Supervisor process an alert", async () => {
    const process = vi.fn().mockResolvedValue(ALERT);
    renderDashboard("SUPERVISOR", services(), { alerts: { process } as unknown as AlertService });

    fireEvent.click(await screen.findByRole("button", { name: /Marquer l'alerte R1/ }));

    await waitFor(() => expect(process).toHaveBeenCalledWith("01A"));
    expect(await screen.findByText("Alerte R1 de 3c6444 traitée.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Voir les 4 alertes actives" })).toHaveAttribute("href", "/alerts");
  });

  it("explains a refused processing", async () => {
    const process = vi.fn().mockRejectedValue(new ApiError(409));
    renderDashboard("SUPERVISOR", services(), { alerts: { process } as unknown as AlertService });

    fireEvent.click(await screen.findByRole("button", { name: /Marquer l'alerte R1/ }));

    expect(await screen.findByText("Cette alerte a déjà été traitée.")).toBeInTheDocument();
  });

  it.each([
    ["Mettre en pause", "pause", "Collecte mise en pause."],
    ["Lancer maintenant", "runNow", "Collecte lancée."],
  ])("lets a Supervisor use %s", async (button, method, message) => {
    const action = vi.fn().mockResolvedValue(undefined);
    const collection = { pause: action, resume: action, runNow: action } as unknown as CollectionService;
    renderDashboard("SUPERVISOR", services(), { collection });

    fireEvent.click(await screen.findByRole("button", { name: button }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(action).toHaveBeenCalledTimes(1);
    expect(method).toBeTruthy();
  });

  it("resumes a paused collection", async () => {
    const paused = new DashboardData(0, 0, 0, [], new CollectionSummary(true, true, false, null, null, []));
    const resume = vi.fn().mockResolvedValue(undefined);
    const collection = { resume } as unknown as CollectionService;
    renderDashboard("SUPERVISOR", services({ load: vi.fn().mockResolvedValue(paused) }), { collection });

    fireEvent.click(await screen.findByRole("button", { name: "Reprendre" }));

    await waitFor(() => expect(resume).toHaveBeenCalled());
  });

  it("explains a refused action of the collection", async () => {
    const runNow = vi.fn().mockRejectedValue(new ApiError(409));
    renderDashboard("SUPERVISOR", services(), { collection: { runNow } as unknown as CollectionService });

    fireEvent.click(await screen.findByRole("button", { name: "Lancer maintenant" }));

    await waitFor(() => expect(runNow).toHaveBeenCalled());
    expect(await screen.findByText(/désactivée, déjà en cours/)).toBeInTheDocument();
  });

  it("asks the chart again when the period changes", async () => {
    const service = renderDashboard("USER");
    await screen.findByRole("region", { name: "Alertes par règle" });

    fireEvent.click(screen.getByRole("button", { name: "7 jours" }));

    await waitFor(() => expect(service.statistics).toHaveBeenCalledWith("7d"));
  });

  it("warns when a part cannot be loaded, and still shows the others", async () => {
    renderDashboard("USER", services({ statistics: vi.fn().mockRejectedValue(new ApiError(500)) }));

    expect(await screen.findByText(/n'ont pas pu être chargées/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Alertes actives" })).toBeInTheDocument();
  });

  it("says nothing is shown while the first answer is awaited, and warns when it never comes", async () => {
    renderDashboard("USER", services({ load: vi.fn().mockRejectedValue(new ApiError(500)) }));

    expect(await screen.findByText(/n'ont pas pu être chargées/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Alertes actives" })).not.toBeInTheDocument();
  });

  it("follows an aircraft named in the search box, with its flight and its alert", async () => {
    const service = renderDashboard("USER");
    const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });

    fireEvent.change(search, { target: { value: "f-gkxa" } });
    fireEvent.submit(search);

    const card = await screen.findByRole("region", { name: "Aéronef suivi" });
    expect(card).toHaveTextContent("F-GKXA");
    expect(card).toHaveTextContent("R1");
    expect(card.querySelector("svg[role='img']")).not.toBeNull();
    expect(screen.getByRole("button", { name: "Ouvrir la fiche" })).toBeEnabled();
    expect(service.flightOf).toHaveBeenCalledWith("01AIRCRAFT");
  });

  it("opens the record of the followed aircraft in the aircraft page", async () => {
    const lookup = { search: vi.fn() } as unknown as AircraftService;
    renderWithLocation("USER", services(), lookup);
    const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
    fireEvent.change(search, { target: { value: "f-gkxa" } });
    fireEvent.submit(search);
    await screen.findByRole("region", { name: "Aéronef suivi" });

    fireEvent.click(screen.getByRole("button", { name: "Ouvrir la fiche" }));

    expect(screen.getByTestId("where")).toHaveTextContent("/aircraft/01AIRCRAFT");
    expect(lookup.search).not.toHaveBeenCalled();
  });

  describe("when the collection of the source is off", () => {
    const OFF = new CollectionSummary(false, false, false, null, null, [], "adsbfi", 5);
    const PREVIEWED = new DashboardData(0, 0, 0, [], OFF, []);

    it("says the traffic is a live preview, and shows it", async () => {
      const service = renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }));

      expect(await screen.findByText(/Aperçu direct de adsb\.fi/)).toBeInTheDocument();
      await waitFor(() => expect(service.trackedAircraft).toHaveBeenCalledWith(OFF));
    });

    it("follows an aircraft without asking for a flight the base does not have", async () => {
      const service = renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }));
      const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
      await waitFor(() => expect(service.trackedAircraft).toHaveBeenCalledWith(OFF));

      fireEvent.change(search, { target: { value: "f-gkxa" } });
      fireEvent.submit(search);

      await screen.findByRole("region", { name: "Aéronef suivi" });
      expect(service.flightOf).not.toHaveBeenCalled();
    });

    /** What the recorder kept of F-GKXA in the browser: three reports, climbing. */
    async function recordedClimb() {
      const store = new MemoryTrackStore();
      for (const [minutes, altitude] of [
        [-4, 3000],
        [-2, 6000],
        [0, 9000],
      ]) {
        const heard = new Date(T0.getTime() + minutes * 60_000);
        await store.record("adsbfi", [new Aircraft("3c6444", "3c6444", "F-GKXA", null, null, heard, 48.7 + minutes / 100, 2.1, altitude, 90, false, 230)], heard.getTime());
      }
      return store;
    }

    async function follow(name: string) {
      const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
      await waitFor(() => expect(screen.getByText(/Aperçu direct de adsb\.fi/)).toBeInTheDocument());
      fireEvent.change(search, { target: { value: name } });
      fireEvent.submit(search);
    }

    it("opens the card of a previewed aircraft with the flight the browser recorded, never an empty profile", async () => {
      renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }), { store: await recordedClimb() });

      await follow("f-gkxa");

      const card = await screen.findByRole("region", { name: "Aéronef suivi" });
      expect(card.querySelector("svg[role='img']")).toHaveAttribute("aria-label", expect.stringContaining("3 points"));
      expect(screen.queryByText("Pas assez de points connus pour tracer le profil.")).not.toBeInTheDocument();
    });

    it("says there are not enough points when the browser recorded nothing of the aircraft", async () => {
      renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }));

      await follow("f-gkxa");

      await screen.findByRole("region", { name: "Aéronef suivi" });
      expect(screen.getByText("Pas assez de points connus pour tracer le profil.")).toBeInTheDocument();
    });

    it("still opens the card when the recorded flight cannot be read", async () => {
      const broken = new MemoryTrackStore();
      vi.spyOn(broken, "observations").mockRejectedValue(new Error("IndexedDB is refused"));
      renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }), { store: broken });

      await follow("f-gkxa");

      expect(await screen.findByRole("region", { name: "Aéronef suivi" })).toHaveTextContent("F-GKXA");
    });

    it("keeps the card of the aircraft followed last when the flight of a former one is read late", async () => {
      const second = new Aircraft("4ca123", "4ca123", "D-AIBD", null, null, T0, 48.9, 2.4, 9500, 80, false);
      const store = new MemoryTrackStore();
      let release: () => void = () => undefined;
      vi.spyOn(store, "observations").mockImplementationOnce(() => new Promise((resolve) => (release = () => resolve([]))));
      renderDashboard("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED), trackedAircraft: vi.fn().mockResolvedValue([AIRCRAFT, second]) }), { store });

      await follow("f-gkxa");
      const search = screen.getByRole("combobox", { name: "Suivre un aéronef" });
      fireEvent.change(search, { target: { value: "d-aibd" } });
      fireEvent.submit(search);
      const card = await screen.findByRole("region", { name: "Aéronef suivi" });
      expect(card).toHaveTextContent("D-AIBD");

      await act(async () => release());

      expect(screen.getByRole("region", { name: "Aéronef suivi" })).toHaveTextContent("D-AIBD");
      expect(screen.getByRole("region", { name: "Aéronef suivi" })).not.toHaveTextContent("F-GKXA");
    });

    async function followPreviewed(aircraftService: AircraftService) {
      renderWithLocation("USER", services({ load: vi.fn().mockResolvedValue(PREVIEWED) }), aircraftService);
      const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
      await waitFor(() => expect(screen.getByText(/Aperçu direct de adsb\.fi/)).toBeInTheDocument());
      fireEvent.change(search, { target: { value: "f-gkxa" } });
      fireEvent.submit(search);
      await screen.findByRole("region", { name: "Aéronef suivi" });
    }

    it("looks the record up in the base by ICAO24 address and opens it", async () => {
      const inBase = new Aircraft("01BASE", "3c6444", "F-GKXA", null, null, T0, 48.8, 2.3);
      const lookup = { search: vi.fn().mockResolvedValue([inBase]) } as unknown as AircraftService;
      await followPreviewed(lookup);

      fireEvent.click(screen.getByRole("button", { name: "Ouvrir la fiche" }));

      await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/aircraft/01BASE"));
      expect(lookup.search).toHaveBeenCalledWith({ icao24: "3c6444", limit: 1 });
    });

    it("says so, and stays on the dashboard, when the base has never heard the aircraft", async () => {
      const lookup = { search: vi.fn().mockResolvedValue([]) } as unknown as AircraftService;
      await followPreviewed(lookup);

      fireEvent.click(screen.getByRole("button", { name: "Ouvrir la fiche" }));

      expect(await screen.findByText(/n'est pas dans la base/)).toBeInTheDocument();
      expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
      expect(screen.getByRole("button", { name: "Ouvrir la fiche" })).toBeEnabled();
    });

    it("says the server is unreachable when the lookup fails", async () => {
      const lookup = { search: vi.fn().mockRejectedValue(new Error("network")) } as unknown as AircraftService;
      await followPreviewed(lookup);

      fireEvent.click(screen.getByRole("button", { name: "Ouvrir la fiche" }));

      expect(await screen.findByText("Le serveur est injoignable. Réessayez plus tard.")).toBeInTheDocument();
      expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
    });

    it("shows no such notice when the source is collected", async () => {
      renderDashboard("USER");
      await screen.findByRole("region", { name: "Alertes actives" });

      expect(screen.queryByText(/Aperçu direct/)).not.toBeInTheDocument();
    });
  });

  it("stops following when the card is closed", async () => {
    renderDashboard("USER");
    const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
    fireEvent.change(search, { target: { value: "F-GKXA" } });
    fireEvent.submit(search);
    await screen.findByRole("region", { name: "Aéronef suivi" });

    fireEvent.click(screen.getByRole("button", { name: "Ne plus suivre" }));

    expect(screen.queryByRole("region", { name: "Aéronef suivi" })).not.toBeInTheDocument();
  });

  it("toggles the follow of the aircraft from its card", async () => {
    renderDashboard("USER");
    const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
    fireEvent.change(search, { target: { value: "F-GKXA" } });
    fireEvent.submit(search);
    const follow = await screen.findByRole("button", { name: "Suivi" });

    fireEvent.click(follow);

    expect(screen.getByRole("button", { name: "Suivre" })).toHaveAttribute("aria-pressed", "false");
  });

  it("still follows an aircraft when its flight cannot be read", async () => {
    renderDashboard("USER", services({ flightOf: vi.fn().mockRejectedValue(new ApiError(500)) }));
    const search = await screen.findByRole("combobox", { name: "Suivre un aéronef" });
    fireEvent.change(search, { target: { value: "3c6444" } });
    fireEvent.submit(search);

    expect(await screen.findByRole("region", { name: "Aéronef suivi" })).toBeInTheDocument();
  });

  it("folds and unfolds the alerts over the map", async () => {
    renderDashboard("USER");
    await screen.findByRole("region", { name: "Alertes actives" });

    fireEvent.click(screen.getByRole("button", { name: "Replier les alertes" }));
    expect(screen.queryByRole("region", { name: "Alertes actives" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Alertes actives (4)" }));
    expect(screen.getByRole("region", { name: "Alertes actives" })).toBeInTheDocument();
  });

  it("keeps the alerts folded, or unfolded, when the page is loaded again", async () => {
    const panel = memoryPanelPreference();
    const service = renderDashboard("USER", services(), { panel });
    await screen.findByRole("region", { name: "Alertes actives" });
    fireEvent.click(screen.getByRole("button", { name: "Replier les alertes" }));
    cleanup();

    renderDashboard("USER", service, { panel });
    await screen.findByRole("button", { name: "Alertes actives (4)" });
    expect(screen.queryByRole("region", { name: "Alertes actives" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Alertes actives (4)" }));
    cleanup();

    renderDashboard("USER", service, { panel });
    expect(await screen.findByRole("region", { name: "Alertes actives" })).toBeInTheDocument();
  });
  describe("when an alert of the map is clicked", () => {
    it("centres the map on its aircraft first, then opens the alert in the alerts for a Supervisor", async () => {
      renderWithLocation("SUPERVISOR");

      fireEvent.click(await screen.findByRole("button", { name: CENTRE }));

      const card = await screen.findByRole("region", { name: "Aéronef suivi" });
      expect(card).toHaveTextContent("F-GKXA");
      expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
      const row = screen.getByRole("button", { name: OPEN }).closest("tr");
      expect(row).toHaveAttribute("aria-selected", "true");

      fireEvent.click(screen.getByRole("button", { name: OPEN }));

      expect(screen.getByTestId("where")).toHaveTextContent("/alerts?alert=01A");
    });

    it("only centres the map for a User, who has no alerts page", async () => {
      renderWithLocation("USER");

      fireEvent.click(await screen.findByRole("button", { name: CENTRE }));
      await screen.findByRole("region", { name: "Aéronef suivi" });
      fireEvent.click(screen.getByRole("button", { name: CENTRE }));

      expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
      expect(screen.getByRole("region", { name: "Aéronef suivi" })).toBeInTheDocument();
    });

    it("centres again, instead of opening the alert, once the aircraft is no longer followed", async () => {
      renderWithLocation("SUPERVISOR");
      fireEvent.click(await screen.findByRole("button", { name: CENTRE }));
      await screen.findByRole("region", { name: "Aéronef suivi" });
      fireEvent.click(screen.getByRole("button", { name: "Ne plus suivre" }));

      fireEvent.click(screen.getByRole("button", { name: CENTRE }));

      expect(await screen.findByRole("region", { name: "Aéronef suivi" })).toBeInTheDocument();
      expect(screen.getByTestId("where")).toHaveTextContent(/^\/$/);
    });

    it("goes straight to the alerts when its aircraft is not on the map, for a Supervisor", async () => {
      renderWithLocation("SUPERVISOR", services({ trackedAircraft: vi.fn().mockResolvedValue([]) }));

      fireEvent.click(await screen.findByRole("button", { name: CENTRE }));

      expect(screen.getByTestId("where")).toHaveTextContent("/alerts?alert=01A");
      expect(screen.queryByRole("region", { name: "Aéronef suivi" })).not.toBeInTheDocument();
    });
  });
});
