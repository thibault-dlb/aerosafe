import { type PointerEvent, useState } from "react";

import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { ScorePoint } from "@/models/Anomaly";
import { ScoreScale } from "@/services/ScoreScale";
import { TimeCursor } from "@/services/TimeCursor";

import styles from "./ScoreChart.module.css";

export interface ScoreChartProps {
  points: ScorePoint[];
  /** Score above which the rule `IA` alerts; no line without it. */
  threshold: number | null;
  /** The time axis, in milliseconds; by default the time of the first and of the last score. */
  domain?: readonly [number, number];
  /** The instant pointed at on a chart sharing this axis. Given with `onCursor`, the chart follows it. */
  cursor?: number | null;
  onCursor?: (time: number | null) => void;
  /** An instant to mark, such as the one of an alert. */
  mark?: { at: Date; label: string } | null;
  /** The small form, for a side panel: fewer graduations and no list of the instants. */
  compact?: boolean;
}

/** The two sizes of the chart: its drawing is scaled to the room it has, its text is not. */
const SIZES = {
  wide: { width: 840, height: 170, ticks: ScoreScale.TICKS },
  compact: { width: 300, height: 130, ticks: [0, 90, 99, 99.9] },
} as const;
const LEFT = 44;
const RIGHT = 8;
const TOP = 8;
const BOTTOM = 20;
/** Two scores further apart than this are not joined: the flight was not scored in between. */
const LONGEST_STEP_MS = 3 * 60_000;

function runs(points: ScorePoint[]): ScorePoint[][] {
  const result: ScorePoint[][] = [];
  points.forEach((point, index) => {
    const previous = points[index - 1];
    if (!previous || point.at.getTime() - previous.at.getTime() > LONGEST_STEP_MS) result.push([]);
    result[result.length - 1].push(point);
  });
  return result;
}

/** The anomaly score of a flight over time, with the threshold of the rule `IA`. */
export default function ScoreChart({ points, threshold, domain, cursor = null, onCursor, mark = null, compact = false }: ScoreChartProps) {
  const { t, language } = usePreferences();
  const [hover, setHover] = useState<number | null>(null);
  const { width: WIDTH, height: HEIGHT, ticks } = SIZES[compact ? "compact" : "wide"];

  const times = points.map((point) => point.at.getTime());
  const [first, last] = domain ?? [Math.min(...times), Math.max(...times)];
  const x = (time: number) => LEFT + ((time - first) / (last - first || 1)) * (WIDTH - LEFT - RIGHT);
  const y = (score: number) => TOP + (1 - ScoreScale.position(score) / ScoreScale.TOP) * (HEIGHT - TOP - BOTTOM);
  const clock = (time: number) => new Date(time).toLocaleTimeString(language, { hour: "2-digit", minute: "2-digit" });
  const above = threshold === null ? [] : points.filter((point) => point.score >= threshold);
  const highest = Math.max(...points.map((point) => point.score));
  const reading = (point: ScorePoint) => ({
    time: clock(point.at.getTime()),
    score: ScoreScale.format(point.score, language),
    factor: t(`factor.${point.factor}` as TranslationKey),
  });

  function onMove(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    if (box.width === 0) return;
    const time = TimeCursor.at(((event.clientX - box.left) / box.width) * WIDTH, LEFT, WIDTH - RIGHT, [first, last]);
    if (onCursor) onCursor(time);
    else setHover(TimeCursor.nearest(times, time, Infinity));
  }

  const following = onCursor !== undefined;
  const index = following ? (cursor === null ? null : TimeCursor.nearest(times, cursor)) : hover;
  const shown = index === null ? null : points[index];
  const crossAt = following ? cursor : (shown?.at.getTime() ?? null);
  const markAt = mark ? mark.at.getTime() : null;
  return (
    <figure className={styles.figure}>
      <figcaption className={styles.reading}>{shown ? t("flight.scores.reading", reading(shown)) : ""}</figcaption>
      <svg
        className={styles.chart}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={t("flight.scores.label", { max: ScoreScale.format(highest, language) })}
        onPointerMove={onMove}
        onPointerLeave={() => (onCursor ? onCursor(null) : setHover(null))}
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <path className={styles.grid} d={`M${LEFT} ${y(tick)}H${WIDTH - RIGHT}`} />
            <text className={styles.label} x={LEFT - 6} y={y(tick) + 3} textAnchor="end">
              {ScoreScale.format(tick, language)}
            </text>
          </g>
        ))}
        {threshold !== null && (
          <g>
            <path className={styles.threshold} d={`M${LEFT} ${y(threshold)}H${WIDTH - RIGHT}`} />
            <text className={styles.thresholdLabel} x={WIDTH - RIGHT} y={y(threshold) - 4} textAnchor="end">
              {t("diagram.threshold")} {ScoreScale.format(threshold, language)}
            </text>
          </g>
        )}
        {markAt !== null && markAt >= first && markAt <= last && (
          <g>
            <path className={styles.mark} d={`M${x(markAt)} ${TOP}V${HEIGHT - BOTTOM}`} />
            <text className={styles.markLabel} x={x(markAt) + 4} y={HEIGHT - BOTTOM - 4}>
              {mark?.label}
            </text>
          </g>
        )}
        {runs(points).map((run) => (
          <path
            key={run[0].at.getTime()}
            className={styles.line}
            d={run.map((point, step) => `${step ? "L" : "M"}${x(point.at.getTime()).toFixed(1)} ${y(point.score).toFixed(1)}`).join("") + (run.length === 1 ? "h0.1" : "")}
          />
        ))}
        {above.map((point) => (
          <circle key={point.at.getTime()} className={styles.point} cx={x(point.at.getTime())} cy={y(point.score)} r={4} />
        ))}
        {crossAt !== null && <path className={styles.cross} d={`M${x(crossAt)} ${TOP}V${HEIGHT - BOTTOM}`} />}
        {shown && <circle className={styles.point} cx={x(shown.at.getTime())} cy={y(shown.score)} r={4} />}
        <text className={styles.label} x={LEFT} y={HEIGHT - 5}>
          {clock(first)}
        </text>
        <text className={styles.label} x={WIDTH - RIGHT} y={HEIGHT - 5} textAnchor="end">
          {clock(last)}
        </text>
      </svg>
      {!compact && above.length > 0 && (
        <details className={styles.data}>
          <summary>
            {t("flight.scores.above")} ({above.length})
          </summary>
          <ul>
            {above.map((point) => (
              <li key={point.at.getTime()} className="mono">
                {t("flight.scores.reading", reading(point))}
              </li>
            ))}
          </ul>
        </details>
      )}
    </figure>
  );
}
