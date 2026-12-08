import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { ScoreBin } from "@/models/Anomaly";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";

export interface ScoreDistributionProps {
  bins: ScoreBin[];
  threshold: number | null;
}

/** How the scores of a period spread: a bar and the figures for each range, as one table. */
export default function ScoreDistribution({ bins, threshold }: ScoreDistributionProps) {
  const { t, language } = usePreferences();
  const total = bins.reduce((sum, bin) => sum + bin.count, 0);

  if (total === 0) return <p className={styles.muted}>{t("anomalies.scores.empty")}</p>;

  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">{t("anomalies.scores.column")}</th>
          <th scope="col" className={styles.barColumn}>
            {t("anomalies.scores.share")}
          </th>
          <th scope="col" className={styles.number}>
            {t("anomalies.scores.count")}
          </th>
        </tr>
      </thead>
      <tbody>
        {bins.map((bin) => {
          const share = bin.count / total;
          const above = threshold !== null && bin.lower >= threshold;
          return (
            <tr key={bin.lower}>
              <th scope="row" className={styles.range}>
                {t("anomalies.scores.range", {
                  lower: ScoreScale.format(bin.lower, language),
                  upper: ScoreScale.format(bin.upper, language),
                })}
                {above && <span className={styles.tag}>{t("anomalies.scores.above")}</span>}
              </th>
              <td>
                <span className={styles.meter}>
                  <i
                    className={above ? styles.barAi : styles.barQuiet}
                    style={{ width: `${share * 100}%`, minWidth: bin.count ? "2px" : 0 }}
                    aria-hidden="true"
                  />
                  <span className="mono">{ScoreScale.percent(share, language, share < 0.1 ? 2 : 0)}</span>
                </span>
              </td>
              <td className={`${styles.number} mono`}>{bin.count.toLocaleString(language)}</td>
            </tr>
          );
        })}
      </tbody>
    </Table>
  );
}
