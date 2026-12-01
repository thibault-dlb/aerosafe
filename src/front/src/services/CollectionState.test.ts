import { describe, expect, it, vi } from "vitest";

import type { DashboardJson } from "@/models/Dashboard";
import type { ApiClient } from "@/services/ApiClient";

import { CollectionState } from "./CollectionState";

function dashboard(enabled: boolean, periodSeconds = 5): DashboardJson {
  return {
    counters: { active_alerts: 0, unprocessed_alerts: 0, alerts_24h: 0 },
    active_alerts: [],
    latest_alerts: [],
    collection: {
      source: "adsbfi",
      period_seconds: periodSeconds,
      enabled,
      paused: false,
      running: false,
      last_success_at: null,
      remaining_credits: null,
      recent_runs: [],
    },
  } as unknown as DashboardJson;
}

function state(get = vi.fn().mockResolvedValue(dashboard(false)), now = { value: 0 }) {
  return { collection: new CollectionState({ get } as unknown as ApiClient, () => now.value), get, now };
}

describe("CollectionState", () => {
  it("reads the collection of the source it is asked about from the dashboard", async () => {
    const { collection, get } = state();

    const summary = await collection.of("opensky");

    expect(get).toHaveBeenCalledWith("/v1/dashboard?source=opensky");
    expect(summary.enabled).toBe(false);
    expect(summary.periodSeconds).toBe(5);
  });

  it("asks once for the readers of the same minute, and again after it", async () => {
    const { collection, get, now } = state();

    await Promise.all([collection.of("adsbfi"), collection.of("adsbfi")]);
    now.value = CollectionState.TTL_MS - 1;
    await collection.of("adsbfi");
    expect(get).toHaveBeenCalledTimes(1);

    now.value = CollectionState.TTL_MS;
    await collection.of("adsbfi");
    expect(get).toHaveBeenCalledTimes(2);
  });

  it("keeps the two sources apart", async () => {
    const { collection, get } = state();

    await collection.of("opensky");
    await collection.of("adsbfi");

    expect(get).toHaveBeenCalledTimes(2);
  });

  it("shares one reader between the recorder and the pages", () => {
    expect(CollectionState.shared()).toBe(CollectionState.shared());
  });

  it("does not keep a failed reading", async () => {
    const get = vi.fn().mockRejectedValueOnce(new Error("down")).mockResolvedValue(dashboard(true));
    const { collection } = state(get);

    await expect(collection.of("adsbfi")).rejects.toThrow("down");
    const summary = await collection.of("adsbfi");

    expect(summary.enabled).toBe(true);
    expect(get).toHaveBeenCalledTimes(2);
  });
});
