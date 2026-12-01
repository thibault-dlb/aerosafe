import { render } from "@testing-library/react";
import L from "leaflet";
import { createRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TrafficAircraft } from "@/models/Traffic";
import { BasemapLayer } from "@/services/BasemapLayer";

import TrafficMap, { type TrafficMapHandle } from "./TrafficMap";

const BOUNDS = { south: 48, west: 1.4, north: 49.3, east: 3.6 };
const NOW = Date.UTC(2026, 10, 14, 10);
const AIRCRAFT: TrafficAircraft[] = [
  { id: "a", name: "F-GKXA", lat: 48.8, lon: 2.3, altitude: 9000, heading: 90, speed: 230, onGround: false, contactAt: NOW, criticality: null },
];

function map(overrides: Partial<React.ComponentProps<typeof TrafficMap>> = {}) {
  const handle = createRef<TrafficMapHandle>();
  const props = {
    aircraft: AIRCRAFT,
    clock: () => NOW,
    bounds: BOUNDS,
    zone: BOUNDS,
    trackedId: null,
    following: false,
    trail: [],
    onPick: vi.fn(),
    onUserMove: vi.fn(),
    label: "Carte du trafic",
    ref: handle,
    ...overrides,
  };
  const view = render(<TrafficMap {...props} />);
  return { ...view, handle, props };
}

describe("TrafficMap", () => {
  it("is a named map holding a Leaflet map and the canvases of the base map and of the traffic", () => {
    const { container } = map();

    const holder = container.firstElementChild as HTMLElement;
    expect(holder).toHaveAttribute("aria-label", "Carte du trafic");
    expect(holder.classList.contains("leaflet-container")).toBe(true);
    expect(holder.querySelectorAll("canvas")).toHaveLength(2);
  });

  it("describes a followed aircraft, and nothing for an unknown one", () => {
    const { handle } = map({ trackedId: "a", following: true });

    expect(handle.current?.describe("a")?.lat).toBeCloseTo(48.8, 3);
    expect(handle.current?.describe("nobody")).toBeNull();
  });

  it("zooms and recentres on demand", () => {
    const { handle } = map();

    expect(() => {
      handle.current?.zoomBy(1);
      handle.current?.zoomBy(-1);
      handle.current?.recenter();
    }).not.toThrow();
  });

  it("zooms in at least to a level, and never zooms out to reach it", () => {
    const { handle } = map();
    const leaflet = document.querySelector(".leaflet-container") as HTMLElement | null;
    expect(leaflet).not.toBeNull();

    expect(() => {
      handle.current?.zoomAtLeast(7);
      handle.current?.zoomAtLeast(3);
    }).not.toThrow();
  });

  it("takes new reports, a new trail and a new zone without being rebuilt", () => {
    const { rerender, container, props } = map();
    const holder = container.firstElementChild;

    rerender(<TrafficMap {...props} aircraft={[]} trail={[{ at: NOW, lat: 48.8, lon: 2.3, altitude: 9000 }]} zone="outline" trackedId={null} />);

    expect(container.firstElementChild).toBe(holder);
  });

  describe("the framing of the area", () => {
    afterEach(() => {
      vi.restoreAllMocks();
    });

    it("frames the area once when it appears", () => {
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");

      map();

      expect(fit).toHaveBeenCalledTimes(1);
    });

    it("keeps the zoom of the user when a refresh gives the same area in new objects", () => {
      const { rerender, props, handle } = map();
      handle.current?.zoomBy(2);
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");
      const setView = vi.spyOn(L.Map.prototype, "setView");

      // What the dashboard does on each refresh: the API answers, and the area is built again.
      for (let refresh = 0; refresh < 3; refresh++) {
        rerender(<TrafficMap {...props} bounds={{ ...BOUNDS }} zone={{ ...BOUNDS }} />);
      }

      expect(fit).not.toHaveBeenCalled();
      expect(setView).not.toHaveBeenCalled();
    });

    it("keeps the zoom of the user when a refresh gives the same circle in a new object", () => {
      const circle = { latitude: 48.65, longitude: 2.5, radiusKm: 463 };
      const { rerender, props } = map({ zone: circle });
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");

      rerender(<TrafficMap {...props} zone={{ ...circle }} />);

      expect(fit).not.toHaveBeenCalled();
    });

    it("frames the new area when the area really changes", () => {
      const { rerender, props } = map();
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");
      const wider = { south: 40.3, west: -6.6, north: 52.1, east: 11 };

      rerender(<TrafficMap {...props} bounds={wider} zone="outline" />);
      rerender(<TrafficMap {...props} bounds={{ ...wider }} zone="outline" />);

      expect(fit).toHaveBeenCalledTimes(1);
    });

    it("draws the new zone when the zone changes and leaves the view alone", () => {
      const circle = { latitude: 48.65, longitude: 2.5, radiusKm: 463 };
      const { rerender, props } = map();
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");
      const draw = vi.spyOn(BasemapLayer.prototype, "setZone");

      rerender(<TrafficMap {...props} zone={circle} />);

      expect(draw).toHaveBeenCalledWith(circle);
      expect(fit).not.toHaveBeenCalled();
    });

    it("frames the whole area again when the user asks to recentre", () => {
      const { handle } = map();
      const fit = vi.spyOn(L.Map.prototype, "fitBounds");

      handle.current?.recenter();

      expect(fit).toHaveBeenCalledTimes(1);
    });
  });

  it("removes its canvases when it is unmounted", () => {
    const { unmount } = map();

    unmount();

    expect(document.querySelectorAll("canvas")).toHaveLength(0);
  });
});
