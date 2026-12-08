/**
 * The instant pointed at on charts that share one time axis: the profiles of a flight and its
 * anomaly score. Pointing at one of them shows the same instant on the others.
 */
export class TimeCursor {
  /** A point further than this from the instant pointed at is not read: the chart has a hole there. */
  static readonly NEAREST_MS = 90_000;

  /** The instant under the pointer, from its place on the drawn axis, kept inside the axis. */
  static at(offset: number, left: number, right: number, [start, end]: readonly [number, number]): number {
    const share = right > left ? (offset - left) / (right - left) : 0;
    return start + Math.min(1, Math.max(0, share)) * (end - start);
  }

  /** The index of the point nearest `time`, or `null` when none is close enough. */
  static nearest(times: readonly number[], time: number, within = TimeCursor.NEAREST_MS): number | null {
    let best: number | null = null;
    times.forEach((candidate, index) => {
      if (best === null || Math.abs(candidate - time) < Math.abs(times[best] - time)) best = index;
    });
    return best !== null && Math.abs(times[best] - time) <= within ? best : null;
  }
}
