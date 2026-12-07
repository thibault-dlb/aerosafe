import RuleIcon from "@/components/ui/RuleIcon";
import Table from "@/components/ui/Table";
import { usePreferences } from "@/hooks/usePreferences";
import type { RuleCountJson } from "@/models/Anomaly";
import { Formatter } from "@/services/Formatter";
import { RuleLabels } from "@/services/RuleLabels";

import styles from "./Anomalies.module.css";

/** The rules whose alerts the AI module gives its opinion on. */
const JUDGED = ["R3", "R4", "R5", "IA"];

/** The alerts of each rule over the period, with what the module thinks of their data. */
export default function RuleCounts({ rules }: { rules: RuleCountJson[] }) {
  const { t } = usePreferences();

  if (rules.length === 0) return <p className={styles.muted}>{t("anomalies.rules.empty")}</p>;

  return (
    <>
      <Table>
        <thead>
          <tr>
            <th scope="col">{t("anomalies.rules.rule")}</th>
            <th scope="col" className={styles.number}>
              {t("anomalies.rules.alerts")}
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
