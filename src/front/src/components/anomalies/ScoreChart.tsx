import { type PointerEvent, useState } from "react";

import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { ScorePoint } from "@/models/Anomaly";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./ScoreChart.module.css";

export interface ScoreChartProps {
  points: ScorePoint[];
  /** Score above which the rule `IA` alerts; no line without it. */
  threshold: number | null;
}

const WIDTH = 840;
const HEIGHT = 170;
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
export default function ScoreChart({ points, threshold }: ScoreChartProps) {
  const { t, language } = usePreferences();
  const [hover, setHover] = useState<number | null>(null);

  const times = points.map((point) => point.at.getTime());
  const [first, last] = [Math.min(...times), Math.max(...times)];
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
    const at = ((event.clientX - box.left) / box.width) * WIDTH;
    let nearest = 0;
    points.forEach((point, index) => {
      if (Math.abs(x(point.at.getTime()) - at) < Math.abs(x(points[nearest].at.getTime()) - at)) nearest = index;
    });
    setHover(nearest);
  }

  const shown = hover === null ? null : points[hover];
  return (
    <figure className={styles.figure}>
      <figcaption className={styles.reading}>{shown ? t("flight.scores.reading", reading(shown)) : ""}</figcaption>
      <svg
        className={styles.chart}
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={t("flight.scores.label", { max: ScoreScale.format(highest, language) })}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        {ScoreScale.TICKS.map((tick) => (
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
        {runs(points).map((run) => (
          <path
            key={run[0].at.getTime()}
            className={styles.line}
            d={run.map((point, index) => `${index ? "L" : "M"}${x(point.at.getTime()).toFixed(1)} ${y(point.score).toFixed(1)}`).join("") + (run.length === 1 ? "h0.1" : "")}
          />
        ))}
        {above.map((point) => (
          <circle key={point.at.getTime()} className={styles.point} cx={x(point.at.getTime())} cy={y(point.score)} r={4} />
        ))}
        {shown && (
          <>
            <path className={styles.cross} d={`M${x(shown.at.getTime())} ${TOP}V${HEIGHT - BOTTOM}`} />
            <circle className={styles.point} cx={x(shown.at.getTime())} cy={y(shown.score)} r={4} />
          </>
        )}
        <text className={styles.label} x={LEFT} y={HEIGHT - 5}>
          {clock(first)}
        </text>
        <text className={styles.label} x={WIDTH - RIGHT} y={HEIGHT - 5} textAnchor="end">
          {clock(last)}
        </text>
      </svg>
      {above.length > 0 && (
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
