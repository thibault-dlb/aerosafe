import { Link } from "react-router-dom";

import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { Anomaly } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";
import VerdictMark from "./VerdictMark";

export interface TopAnomaliesProps {
  anomalies: Anomaly[];
  /** Said when the list is empty. */
  empty?: string;
}

/** The flights the model found the most unusual over the period, at their highest score, with
 * what the module thinks of the data at that moment. */
export default function TopAnomalies({ anomalies, empty }: TopAnomaliesProps) {
  const { t, language } = usePreferences();

  if (anomalies.length === 0) return <p className={styles.muted}>{empty ?? t("anomalies.scores.empty")}</p>;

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
          <th scope="col">{t("anomalies.top.data")}</th>
          <th scope="col">{t("anomalies.top.flight")}</th>
        </tr>
      </thead>
      <tbody>
        {anomalies.map((anomaly) => (
          <tr key={anomaly.flightId}>
            <td>
              <Link to={`/aircraft/${anomaly.aircraftId}`} className="mono">
                {anomaly.aircraftName}
              </Link>
              {anomaly.aircraftType && (
                <>
                  {" "}
                  <span className={styles.type}>{anomaly.aircraftType}</span>
                </>
              )}
            </td>
            <td className="mono">{Formatter.date(anomaly.at)}</td>
            <td className={`${styles.number} mono`}>{ScoreScale.column(anomaly.score, language)}</td>
            <td>{t(`factor.${anomaly.factor}` as TranslationKey)}</td>
            <td>
              <VerdictMark verdict={anomaly.verdict} />
            </td>
            <td>
              <Link to={`/flights/${anomaly.flightId}`} aria-label={t("anomalies.top.flightLabel", { aircraft: anomaly.aircraftName })}>
                {t("anomalies.top.flight")}
              </Link>
            </td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}
