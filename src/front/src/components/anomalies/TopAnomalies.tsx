import { Link } from "react-router-dom";

import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { Anomaly } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";

/** The flights the model found the most unusual over the period, at their highest score. */
export default function TopAnomalies({ anomalies }: { anomalies: Anomaly[] }) {
  const { t, language } = usePreferences();

  if (anomalies.length === 0) return <p className={styles.muted}>{t("anomalies.scores.empty")}</p>;

  return (
    <Table>
      <thead>
        <tr>
          <th scope="col">{t("anomalies.top.aircraft")}</th>
          <th scope="col">{t("anomalies.top.at")}</th>
          <th scope="col" className={styles.number}>
            {t("anomalies.top.score")}
          </th>
          <th scope="col">{t("anomalies.top.factor")}</th>
          <th scope="col">{t("anomalies.top.flight")}</th>
        </tr>
      </thead>
      <tbody>
        {anomalies.map((anomaly) => (
          <tr key={anomaly.flightId}>
            <td>
              <Link to={`/aircraft/${anomaly.aircraftId}`} className="mono">
                {anomaly.icao24}
              </Link>
            </td>
            <td className="mono">{Formatter.date(anomaly.at)}</td>
            <td className={`${styles.number} mono`}>{ScoreScale.format(anomaly.score, language)}</td>
            <td>{t(`factor.${anomaly.factor}` as TranslationKey)}</td>
            <td>
              <Link to={`/flights/${anomaly.flightId}`} aria-label={t("anomalies.top.flightLabel", { aircraft: anomaly.icao24 })}>
                {t("anomalies.top.flight")}
              </Link>
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
