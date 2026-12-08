import RuleIcon from "@/components/ui/RuleIcon";
import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { RuleCountJson } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { RuleLabels } from "@/services/RuleLabels";
import { ScoreScale } from "@/services/ScoreScale";

import styles from "./Anomalies.module.css";
import VerdictMark from "./VerdictMark";

/** The rules whose alerts the AI module gives its opinion on. */
const JUDGED = ["R3", "R4", "R5", "IA"];

/** The share of the alerts of a rule in each verdict, side by side; the rest is not judged yet. */
function Shares({ rule }: { rule: RuleCountJson }) {
  const { t, language } = usePreferences();
  const parts = [
    ["real", rule.real],
    ["errors", rule.probable_errors],
    ["unsure", rule.unsure],
  ] as const;
  const share = (count: number) => (rule.alerts ? count / rule.alerts : 0);
  return (
    <span
      className={styles.shares}
      title={t("anomalies.rules.sharesTitle", {
        real: ScoreScale.percent(share(rule.real), language),
        errors: ScoreScale.percent(share(rule.probable_errors), language),
        unsure: ScoreScale.percent(share(rule.unsure), language),
      })}
      aria-hidden="true"
    >
      {parts.map(([kind, count]) =>
        count > 0 ? <i key={kind} className={styles[`share_${kind}`]} style={{ width: `${share(count) * 100}%` }} /> : null,
      )}
    </span>
  );
}

/** The alerts of each rule over the period, with what the module thinks of their data. */
export default function RuleCounts({ rules }: { rules: RuleCountJson[] }) {
  const { t } = usePreferences();

  if (rules.length === 0) return <p className={styles.muted}>{t("anomalies.rules.empty")}</p>;

  return (
    <>
      <p className={styles.legend}>
        <VerdictMark verdict="REAL" />
        <VerdictMark verdict="ERROR" />
        <VerdictMark verdict="UNSURE" />
      </p>
      <Table>
        <thead>
          <tr>
            <th scope="col">{t("anomalies.rules.rule")}</th>
            <th scope="col" className={styles.number}>
              {t("anomalies.rules.alerts")}
            </th>
            <th scope="col" className={styles.sharesColumn}>
              {t("anomalies.rules.shares")}
            </th>
            <th scope="col" className={styles.number}>
              {t("anomalies.rules.real")}
            </th>
            <th scope="col" className={styles.number}>
              {t("anomalies.rules.errors")}
            </th>
            <th scope="col" className={styles.number}>
              {t("anomalies.rules.unsure")}
            </th>
          </tr>
        </thead>
        <tbody>
          {rules.map((rule) => {
            const judged = JUDGED.includes(rule.rule_code);
            return (
              <tr key={rule.rule_code}>
                <th scope="row" className={styles.rule}>
                  <RuleIcon code={rule.rule_code} size={18} />
                  {rule.rule_code} · {RuleLabels.name(rule.rule_code, "", t)}
                </th>
                <td className={`${styles.number} mono`}>{rule.alerts}</td>
                <td>{judged ? <Shares rule={rule} /> : <span className={styles.notJudged}>{t("anomalies.rules.notJudged")}</span>}</td>
                {[rule.real, rule.probable_errors, rule.unsure].map((count, index) => (
                  <td key={index} className={`${styles.number} mono`}>
                    {judged ? count : Formatter.MISSING}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </Table>
      <p className={styles.muted}>{t("anomalies.rules.note")}</p>
    </>
  );
}
