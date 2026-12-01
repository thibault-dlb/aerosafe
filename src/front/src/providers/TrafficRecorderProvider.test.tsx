import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthContext, type AuthStatus } from "@/providers/AuthContext";
import type { TrafficRecorder } from "@/services/TrafficRecorder";
import { fakeSession } from "@/test/auth";

import TrafficRecorderProvider from "./TrafficRecorderProvider";

function recorder() {
  return { start: vi.fn(), stop: vi.fn() } as unknown as TrafficRecorder & { start: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn> };
}

function page(status: AuthStatus, instance: TrafficRecorder) {
  return (
    <AuthContext.Provider value={fakeSession(status, status === "authenticated" ? "USER" : undefined)}>
      <TrafficRecorderProvider recorder={instance}>
        <p>the application</p>
      </TrafficRecorderProvider>
    </AuthContext.Provider>
  );
}

describe("TrafficRecorderProvider", () => {
  it("shows the application and starts recording once a visitor is logged in", () => {
    const instance = recorder();

    render(page("authenticated", instance));

    expect(screen.getByText("the application")).toBeInTheDocument();
    expect(instance.start).toHaveBeenCalledTimes(1);
  });

  it("does not record for a visitor who is not logged in, nor while the session is being looked for", () => {
    const instance = recorder();

    const { rerender } = render(page("loading", instance));
    rerender(page("anonymous", instance));

    expect(screen.getByText("the application")).toBeInTheDocument();
    expect(instance.start).not.toHaveBeenCalled();
  });

  it("starts when the session opens, and stops when it ends", () => {
    const instance = recorder();
    const { rerender } = render(page("anonymous", instance));

    rerender(page("authenticated", instance));
    expect(instance.start).toHaveBeenCalledTimes(1);
    expect(instance.stop).not.toHaveBeenCalled();

    rerender(page("anonymous", instance));
    expect(instance.stop).toHaveBeenCalledTimes(1);
  });

  it("stops when the page is closed", () => {
    const instance = recorder();
    const { unmount } = render(page("authenticated", instance));

    unmount();

    expect(instance.stop).toHaveBeenCalledTimes(1);
  });
});
