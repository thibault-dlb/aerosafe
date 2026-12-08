import { usePreferences } from "@/hooks/usePreferences";
import type { Verdict } from "@/models/Alert";

import styles from "./VerdictMark.module.css";

export interface VerdictMarkProps {
  /** `null`: no alert of the AI, so no opinion on the data. */
  verdict: Verdict | null;
}

/** What the AI module thinks of the data: a coloured mark and its words, never the colour alone. */
export default function VerdictMark({ verdict }: VerdictMarkProps) {
  const { t } = usePreferences();
  if (!verdict) return <span className={styles.none}>{t("anomalies.verdict.none")}</span>;
  return (
    <span className={`${styles.mark} ${styles[verdict]}`}>
      <i aria-hidden="true" />
      {t(`alerts.verdict.${verdict}`)}
    </span>
  );
}
