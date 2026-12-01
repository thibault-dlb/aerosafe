import { type ReactNode, useEffect, useState } from "react";

import { useAuth } from "@/hooks/useAuth";
import { TrafficRecorder } from "@/services/TrafficRecorder";

export interface TrafficRecorderProviderProps {
  children: ReactNode;
  /** What records the traffic. Tests give their own. */
  recorder?: TrafficRecorder;
}

/**
 * Starts the recording of the traffic of the sources that are not collected as soon as a visitor is
 * logged in, whatever page or mode is shown, and stops it when the session ends. It shows nothing.
 */
export default function TrafficRecorderProvider({ children, recorder }: TrafficRecorderProviderProps) {
  const { status } = useAuth();
  const [active] = useState(() => recorder ?? TrafficRecorder.create());

  useEffect(() => {
    if (status !== "authenticated") return;
    active.start();
    return () => active.stop();
  }, [status, active]);

  return <>{children}</>;
}
