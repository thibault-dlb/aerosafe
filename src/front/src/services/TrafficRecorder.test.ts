import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Aircraft } from "@/models/Aircraft";
import { CollectionSummary } from "@/models/Dashboard";

import { MemoryTrackStore } from "./MemoryTrackStore";
import { TrackStore } from "./TrackStore";
import { TrackStores } from "./TrackStores";
import { TrafficRecorder } from "./TrafficRecorder";

const START = Date.UTC(2026, 12 - 1, 1, 10);

function heard(icao24: string, at: number) {
  return new Aircraft(icao24, icao24, null, null, null, new Date(at), 48.8, 2.3, 9000, 90, false, 230);
}

function summary(enabled: boolean, periodSeconds: number | null = null) {
  return new CollectionSummary(enabled, false, false, null, null, [], "adsbfi", periodSeconds);
}

function recorder(options: { enabled?: Partial<Record<"opensky" | "adsbfi", boolean>>; period?: number | null } = {}) {
  const store = new MemoryTrackStore();
  // Each reading shows an aircraft heard now: the source gives a new report each time.
  const preview = vi.fn(async (source: "opensky" | "adsbfi") => (source ? [heard("3c6444", Date.now())] : []));
  const of = vi.fn(async (source: "opensky" | "adsbfi") => summary(options.enabled?.[source] ?? false, options.period ?? null));
  const instance = new TrafficRecorder({ preview }, { of }, store, () => Date.now());
  return { instance, store, preview, of };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(START);
});
afterEach(() => vi.useRealTimers());

describe("TrafficRecorder", () => {
  it("records the traffic of both live sources as soon as it starts, when neither is collected", async () => {
    const { instance, store, preview } = recorder();

    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(preview).toHaveBeenCalledWith("opensky");
    expect(preview).toHaveBeenCalledWith("adsbfi");
    expect(await store.observations("opensky", "3c6444")).toHaveLength(1);
    expect(await store.observations("adsbfi", "3c6444")).toHaveLength(1);
    expect(instance.isRecording("opensky")).toBe(true);
    expect(instance.isRecording("adsbfi")).toBe(true);
    instance.stop();
  });

  it("leaves a collected source alone, the base having its history, and looks at it again later", async () => {
    const { instance, store, preview, of } = recorder({ enabled: { opensky: true } });

    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(preview).not.toHaveBeenCalledWith("opensky");
    expect(preview).toHaveBeenCalledWith("adsbfi");
    expect(instance.isRecording("opensky")).toBe(false);
    expect(await store.observations("opensky", "3c6444")).toEqual([]);

    of.mockImplementation(async () => summary(false));
    await vi.advanceTimersByTimeAsync(TrafficRecorder.COLLECTED_MS);

    expect(preview).toHaveBeenCalledWith("opensky");
    expect(instance.isRecording("opensky")).toBe(true);
    instance.stop();
  });

  it("stops recording a source once its collection is turned on", async () => {
    const { instance, of } = recorder();
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(instance.isRecording("adsbfi")).toBe(true);

    of.mockImplementation(async () => summary(true));
    await vi.advanceTimersByTimeAsync(TrafficRecorder.PERIOD_MS.opensky);

    expect(instance.isRecording("adsbfi")).toBe(false);
    instance.stop();
  });

  it("reads each source at its own pace: 5 seconds for adsb.fi, 30 for OpenSky", async () => {
    const { instance, preview } = recorder();
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    const readings = (source: string) => preview.mock.calls.filter(([asked]) => asked === source).length;
    expect([readings("adsbfi"), readings("opensky")]).toEqual([1, 1]);

    await vi.advanceTimersByTimeAsync(30_000);

    expect([readings("adsbfi"), readings("opensky")]).toEqual([7, 2]);
    instance.stop();
  });

  it("follows the pace the dashboard gives for the collection of the source", async () => {
    const { instance, preview } = recorder({ period: 10 });
    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    await vi.advanceTimersByTimeAsync(10_000);

    expect(preview.mock.calls.filter(([asked]) => asked === "adsbfi")).toHaveLength(2);
    expect(preview.mock.calls.filter(([asked]) => asked === "opensky")).toHaveLength(2);
    instance.stop();
  });

  it("waits longer after a failure, then tries again", async () => {
    const { instance, preview } = recorder();
    preview.mockRejectedValueOnce(new Error("429")).mockRejectedValueOnce(new Error("429"));
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(preview).toHaveBeenCalledTimes(2);

    await vi.advanceTimersByTimeAsync(TrafficRecorder.RETRY_MS - 1);
    expect(preview).toHaveBeenCalledTimes(2);

    await vi.advanceTimersByTimeAsync(1);
    expect(preview).toHaveBeenCalledTimes(4);
    instance.stop();
  });

  it("goes on when the dashboard cannot be read", async () => {
    const { instance, preview, of } = recorder();
    // OpenSky is asked about first: its state cannot be read once.
    of.mockRejectedValueOnce(new Error("down"));
    const readings = (source: string) => preview.mock.calls.filter(([asked]) => asked === source).length;
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(readings("opensky")).toBe(0);
    expect(readings("adsbfi")).toBe(1);

    await vi.advanceTimersByTimeAsync(TrafficRecorder.RETRY_MS - 1);
    expect(readings("opensky")).toBe(0);

    await vi.advanceTimersByTimeAsync(1);
    expect(readings("opensky")).toBe(1);
    instance.stop();
  });

  it("does nothing more once stopped, and starting twice does not double it", async () => {
    const { instance, preview } = recorder();
    instance.start();
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(preview).toHaveBeenCalledTimes(2);

    instance.stop();
    await vi.advanceTimersByTimeAsync(60_000);

    expect(preview).toHaveBeenCalledTimes(2);
    expect(instance.isRecording("adsbfi")).toBe(false);
  });

  it("can start again after it stopped", async () => {
    const { instance, preview } = recorder();
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    instance.stop();

    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(preview).toHaveBeenCalledTimes(4);
    instance.stop();
  });

  it("does not run two loops when it is stopped and started again while a reading is on its way", async () => {
    const { instance, preview, store } = recorder();
    // The two readings of the first start hang until they are released, and show another aircraft.
    const releases: (() => void)[] = [];
    preview.mockImplementationOnce(() => new Promise<Aircraft[]>((resolve) => releases.push(() => resolve([heard("aaaaaa", Date.now())]))));
    preview.mockImplementationOnce(() => new Promise<Aircraft[]>((resolve) => releases.push(() => resolve([heard("aaaaaa", Date.now())]))));
    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    // A new login: what React does on a mount in development, and a logout then a login in production.
    instance.stop();
    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    releases.forEach((release) => release());
    await vi.advanceTimersByTimeAsync(30_000);

    const readings = (source: string) => preview.mock.calls.filter(([asked]) => asked === source).length;
    // One hung reading and one loop per source for the second start: adsb.fi every 5 s, OpenSky every 30 s.
    expect(readings("adsbfi")).toBe(1 + 1 + 6);
    expect(readings("opensky")).toBe(1 + 1 + 1);
    // What the stopped loops read late is not recorded.
    expect(await store.observations("adsbfi", "aaaaaa")).toEqual([]);
    expect(await store.observations("opensky", "aaaaaa")).toEqual([]);
    instance.stop();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(readings("adsbfi")).toBe(8);
  });

  it("writes nothing when it is stopped while a reading is on its way", async () => {
    const { instance, store, preview } = recorder();
    let release: (value: Aircraft[]) => void = () => undefined;
    preview.mockImplementation(() => new Promise<Aircraft[]>((resolve) => (release = resolve)));
    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    instance.stop();
    release([heard("3c6444", Date.now())]);
    await vi.advanceTimersByTimeAsync(0);

    expect(await store.observations("adsbfi", "3c6444")).toEqual([]);
    expect(await store.observations("opensky", "3c6444")).toEqual([]);
  });

  it("forgets the reports older than the retention, at most every five minutes", async () => {
    const { instance, store } = recorder();
    const purge = vi.spyOn(store, "purge");

    instance.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(purge).toHaveBeenCalledTimes(1);
    expect(purge).toHaveBeenLastCalledWith(START - TrackStore.RETENTION_MS);

    await vi.advanceTimersByTimeAsync(TrafficRecorder.PURGE_EVERY_MS - 1000);
    expect(purge).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(2000);
    expect(purge).toHaveBeenCalledTimes(2);
    instance.stop();
  });

  it("frees room when the disk is full, and goes on recording", async () => {
    const { instance, store } = recorder();
    const full = new Error("The disk is full");
    full.name = "QuotaExceededError";
    // The first writing is OpenSky's: the disk is full for it only.
    vi.spyOn(store, "record").mockRejectedValueOnce(full);
    const purge = vi.spyOn(store, "purge");

    instance.start();
    await vi.advanceTimersByTimeAsync(0);

    expect(purge).toHaveBeenCalledWith(START - TrackStore.RETENTION_MS / 2);
    expect(await store.observations("opensky", "3c6444")).toHaveLength(0);
    await vi.advanceTimersByTimeAsync(TrafficRecorder.RETRY_MS);
    expect(await store.observations("opensky", "3c6444")).toHaveLength(1);
    instance.stop();
  });

  it("goes on when it cannot even free room", async () => {
    const { instance, store, preview } = recorder();
    const full = new Error("The disk is full");
    full.name = "QuotaExceededError";
    vi.spyOn(store, "record").mockRejectedValue(full);
    vi.spyOn(store, "purge").mockRejectedValue(full);

    instance.start();
    await vi.advanceTimersByTimeAsync(TrafficRecorder.RETRY_MS);

    expect(preview.mock.calls.length).toBeGreaterThan(2);
    instance.stop();
  });

  it("is built on the real services and the shared store", () => {
    TrackStores.use(new MemoryTrackStore());

    expect(TrafficRecorder.create()).toBeInstanceOf(TrafficRecorder);

    TrackStores.use(null);
  });
});
