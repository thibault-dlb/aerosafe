import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { AnomalyStatus, DetectionJson } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";

/** The model in use, how it was trained, and what was measured on flights it never saw. */
export default function ModelPanel({ status }: { status: AnomalyStatus }) {
  const { t, language } = usePreferences();
  const { model, slowModel: slow, verdictMetrics: verdict, threshold } = status;
  if (!model) return null;

  const { detection = [], mean_detection: mean, false_alarms_per_hour: alarms } = model.metrics;
  const day = (date: Date) => date.toLocaleDateString(language, { timeZone: "UTC" });
  const bar = (share: number, className: string) => (
    <td>
      <span className={styles.meter}>
        <i className={className} style={{ width: `${share * 100}%` }} aria-hidden="true" />
        <span className="mono">{ScoreScale.percent(share, language)}</span>
      </span>
    </td>
  );
  const scenario = (item: DetectionJson) =>
    t(`anomalies.scenario.${item.kind}` as TranslationKey, {
      amount: item.amount.toLocaleString(language),
      seconds: item.seconds,
    });

  return (
    <>
      <dl className={styles.facts}>
        <dt>{t("anomalies.model.version")}</dt>
        <dd className="mono">{model.version}</dd>
        <dt>{t("anomalies.model.algorithm")}</dt>
        <dd>{model.algorithm}</dd>
        <dt>{t("anomalies.model.data")}</dt>
        <dd>
          {t("anomalies.model.dataValue", {
            windows: model.windows.toLocaleString(language),
            start: day(model.dataFrom),
            end: day(model.dataTo),
          })}
        </dd>
        <dt>{t("anomalies.model.threshold")}</dt>
        <dd className="mono">{threshold === null ? Formatter.MISSING : ScoreScale.format(threshold, language)}</dd>
      </dl>

      {detection.length > 0 && (
        <>
          <h3 className={styles.subtitle}>{t("anomalies.model.detection")}</h3>
          {alarms && (
            <p className={styles.muted}>
              {t("anomalies.model.detectionNote", {
                model: alarms.model.toLocaleString(language),
                rules: alarms.rules_r3_r5.toLocaleString(language),
              })}
            </p>
          )}
          <Table>
            <thead>
              <tr>
                <th scope="col">{t("anomalies.model.anomaly")}</th>
                <th scope="col" className={styles.barColumn}>
                  {t("anomalies.model.ai")}
                </th>
                <th scope="col" className={styles.barColumn}>
                  {t("anomalies.model.movementRules")}
                </th>
              </tr>
            </thead>
            <tbody>
              {detection.map((item) => (
                <tr key={`${item.kind}-${item.amount}-${item.seconds}`}>
                  <th scope="row" className={styles.range}>
                    {scenario(item)}
                  </th>
                  {bar(item.model, styles.barAi)}
                  {bar(item.rules_r3_r5, styles.barQuiet)}
                </tr>
              ))}
              {mean && (
                <tr className={styles.total}>
                  <th scope="row" className={styles.range}>
                    {t("anomalies.model.mean")}
                  </th>
                  {bar(mean.model, styles.barAi)}
                  {bar(mean.rules_r3_r5, styles.barQuiet)}
                </tr>
              )}
            </tbody>
          </Table>
        </>
      )}

      {slow && (
        <>
          <h3 className={styles.subtitle}>{t("anomalies.model.slow")}</h3>
          <p className={styles.verdict}>
            {t("anomalies.model.slowData", {
              windows: slow.windows.toLocaleString(language),
              start: day(slow.dataFrom),
              end: day(slow.dataTo),
            })}
          </p>
          {slow.metrics.mean_detection &&
            slow.metrics.windows_above !== undefined &&
            slow.metrics.windows_above_with_the_airliner_model !== undefined && (
              <p className={styles.verdict}>
                {t("anomalies.model.slowResults", {
                  above: ScoreScale.percent(slow.metrics.windows_above, language, 2),
                  before: ScoreScale.percent(slow.metrics.windows_above_with_the_airliner_model, language),
                  model: ScoreScale.percent(slow.metrics.mean_detection.model, language),
                  rules: ScoreScale.percent(slow.metrics.mean_detection.rules_r3_r5, language),
                })}
              </p>
            )}
        </>
      )}

      {verdict?.decided !== undefined && verdict.accuracy_when_decided !== undefined && (
        <p className={styles.verdict}>
          {t("anomalies.model.verdict", {
            decided: ScoreScale.percent(verdict.decided, language),
            accuracy: ScoreScale.percent(verdict.accuracy_when_decided, language),
          })}
        </p>
      )}
    </>
  );
}
