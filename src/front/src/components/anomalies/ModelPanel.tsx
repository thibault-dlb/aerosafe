import { useState } from "react";

import Chip from "@/components/ui/Chip";
import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { AnomalyStatus, DetectionJson, DetectionModel, VerdictMetricsJson } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { ModelMethod } from "@/services/ModelMethod";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";

type Kind = "airliners" | "slow";

/** The models in use, how they were trained, and what was measured on flights they never saw:
 * the airliners' one, then the slow aircraft's one, in the same form. */
export default function ModelPanel({ status }: { status: AnomalyStatus }) {
  const { t, language } = usePreferences();
  const [kind, setKind] = useState<Kind>("airliners");
  const { model, slowModel, verdictMetrics, threshold } = status;
  if (!model) return null;

  const slow = kind === "slow" && slowModel !== null;
  const shown: DetectionModel = slow ? slowModel : model;
  const { detection = [], mean_detection: mean, false_alarms_per_hour: alarms } = shown.metrics;
  const verdict: VerdictMetricsJson | undefined = slow ? verdictMetrics?.slow_aircraft : (verdictMetrics ?? undefined);
  const day = (date: Date) => date.toLocaleDateString(language, { timeZone: "UTC" });
  const method = ModelMethod.describe(shown.algorithm, t);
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
      {slowModel && (
        <div className={styles.choice} role="group" aria-label={t("anomalies.model.choice")}>
          <Chip pressed={!slow} onClick={() => setKind("airliners")}>
            {t("anomalies.model.airliners")}
          </Chip>
          <Chip pressed={slow} onClick={() => setKind("slow")}>
            {t("anomalies.model.slowAircraft")}
          </Chip>
        </div>
      )}
      {slowModel && <p className={styles.scope}>{t(slow ? "anomalies.model.scope.slow" : "anomalies.model.scope.airliners")}</p>}

      <dl className={styles.facts}>
        <dt>{t("anomalies.model.algorithm")}</dt>
        <dd title={method ? shown.algorithm : undefined}>{method ?? shown.algorithm}</dd>
        <dt>{t("anomalies.model.data")}</dt>
        <dd>
          {t(slow ? "anomalies.model.slowDataValue" : "anomalies.model.dataValue", {
            windows: shown.windows.toLocaleString(language),
            start: day(shown.dataFrom),
            end: day(shown.dataTo),
          })}
        </dd>
        {slow && shown.metrics.windows_above !== undefined && shown.metrics.windows_above_with_the_airliner_model !== undefined && (
          <>
            <dt>{t("anomalies.model.ordinaryAbove")}</dt>
            <dd>
              {t("anomalies.model.ordinaryAboveValue", {
                above: ScoreScale.percent(shown.metrics.windows_above, language, 2),
                before: ScoreScale.percent(shown.metrics.windows_above_with_the_airliner_model, language),
              })}
            </dd>
          </>
        )}
        <dt>{t("anomalies.model.threshold")}</dt>
        <dd className="mono">{threshold === null ? Formatter.MISSING : ScoreScale.format(threshold, language)}</dd>
        <dt>{t("anomalies.model.version")}</dt>
        <dd className="mono">{shown.version}</dd>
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

      {verdict?.decided !== undefined && verdict.accuracy_when_decided !== undefined && (
        <>
          <h3 className={styles.subtitle}>{t("anomalies.model.verdictTitle")}</h3>
          <p className={styles.verdict}>
            {t("anomalies.model.verdict", {
              decided: ScoreScale.percent(verdict.decided, language),
              accuracy: ScoreScale.percent(verdict.accuracy_when_decided, language),
            })}
          </p>
        </>
      )}
    </>
  );
}
