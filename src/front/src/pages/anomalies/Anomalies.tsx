import { useEffect, useMemo, useState } from "react";

import ModelPanel from "@/components/anomalies/ModelPanel";
import RuleCounts from "@/components/anomalies/RuleCounts";
import ScoreDistribution from "@/components/anomalies/ScoreDistribution";
import TopAnomalies from "@/components/anomalies/TopAnomalies";
import Button from "@/components/ui/Button";
import Chip from "@/components/ui/Chip";
import EmptyState from "@/components/ui/EmptyState";
import Notice from "@/components/ui/Notice";
import Panel from "@/components/ui/Panel";
import StatTile from "@/components/ui/StatTile";
import { usePreferences } from "@/hooks/usePreferences";
import type { TranslationKey } from "@/i18n/fr";
import type { AnomalyStatus, Comparison } from "@/models/Anomaly";
import { AnomalyService } from "@/services/AnomalyService";
import { ErrorMessages } from "@/services/ErrorMessages";
import { Formatter } from "@/services/Formatter";

import styles from "./Anomalies.module.css";

/** The lengths of the periods offered, in hours; the API accepts 31 days at most. */
const PERIODS = [1, 24, 168, 744] as const;

export interface AnomaliesProps {
  service?: AnomalyService;
}

/** UC-07: the business rules and the machine learning model over the same traffic. */
export default function Anomalies({ service }: AnomaliesProps) {
  const { t, language } = usePreferences();
  const api = useMemo(() => service ?? new AnomalyService(), [service]);
  const [hours, setHours] = useState<(typeof PERIODS)[number]>(24);
  const [asked, setAsked] = useState(0);
  const [status, setStatus] = useState<AnomalyStatus | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [error, setError] = useState<TranslationKey | null>(null);
  const [loading, setLoading] = useState(true);
  // The most unusual flights, or only those whose data the module finds consistent.
  const [consistentOnly, setConsistentOnly] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.status().then(
      (loaded) => {
        if (!cancelled) setStatus(loaded);
      },
      // The comparison says what is wrong.
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [api]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api.comparison(hours).then(
      (loaded) => {
        if (cancelled) return;
        setComparison(loaded);
        setLoading(false);
      },
      (failure: unknown) => {
        if (cancelled) return;
        setComparison(null);
        setError(ErrorMessages.SUPERVISOR.key(failure));
        setLoading(false);
      },
    );
    return () => {
      cancelled = true;
    };
  }, [api, hours, asked]);

  const nothing = comparison !== null && comparison.scoredWindows === 0 && comparison.rules.length === 0;
  const count = (value: number) => value.toLocaleString(language);

  return (
    <main className={styles.page}>
      <h1 className={styles.title}>{t("anomalies.title")}</h1>
      <Notice>{t("anomalies.intro")}</Notice>
      {status && !status.available && <Notice variant="warning">{t("anomalies.noModel")}</Notice>}
      {status?.available && !status.ruleActive && <Notice variant="warning">{t("anomalies.ruleOff")}</Notice>}

      <div className={styles.filters}>
        <div className={styles.periods} role="group" aria-label={t("anomalies.period")}>
          {PERIODS.map((value) => (
            <Chip key={value} pressed={hours === value} onClick={() => setHours(value)}>
              {t(`anomalies.period.${value}`)}
            </Chip>
          ))}
        </div>
        <Button variant="secondary" disabled={loading} onClick={() => setAsked((times) => times + 1)}>
          {t("anomalies.refresh")}
        </Button>
        {comparison && (
          <span className={styles.range}>
            {t("anomalies.range", { start: Formatter.date(comparison.start), end: Formatter.date(comparison.end) })}
          </span>
        )}
      </div>

      {error && <Notice variant="danger">{t(error)}</Notice>}
      {loading && !error && <p role="status">{t("anomalies.loading")}</p>}

      {nothing && (
        <EmptyState kind="results" title={t("anomalies.empty.title")}>
          {t("anomalies.empty.text")}
        </EmptyState>
      )}

      {comparison && !nothing && (
        <>
          <div className={styles.tiles}>
            <StatTile label={t("anomalies.tile.ai")} value={count(comparison.aiAlerts)} />
            <StatTile
              label={t("anomalies.tile.both")}
              value={count(comparison.both)}
              hint={t("anomalies.tile.bothHint", { minutes: Math.round(comparison.toleranceSeconds / 60) })}
            />
            <StatTile label={t("anomalies.tile.aiOnly")} value={count(comparison.aiOnly)} />
            <StatTile
              label={t("anomalies.tile.rulesOnly")}
              value={count(comparison.rulesOnly)}
              hint={t("anomalies.tile.rulesOnlyHint", { count: comparison.rulesOnlyErrors })}
            />
            <StatTile
              label={t("anomalies.tile.aircraft")}
              value={count(comparison.scoredAircraft)}
              hint={t("anomalies.tile.aircraftHint", { count: count(comparison.scoredWindows) })}
            />
          </div>

          <Panel title={t("anomalies.top.title")}>
            <div className={styles.topChoice} role="group" aria-label={t("anomalies.top.choice")}>
              <Chip pressed={!consistentOnly} onClick={() => setConsistentOnly(false)}>
                {t("anomalies.top.all")}
              </Chip>
              <Chip pressed={consistentOnly} onClick={() => setConsistentOnly(true)}>
                {t("anomalies.top.consistent")}
              </Chip>
            </div>
            <p className={styles.topHint}>{t(consistentOnly ? "anomalies.top.consistentHint" : "anomalies.top.allHint")}</p>
            <TopAnomalies
              anomalies={consistentOnly ? comparison.topConsistent : comparison.top}
              empty={consistentOnly ? t("anomalies.top.consistentEmpty") : undefined}
            />
          </Panel>
          <div className={styles.columns}>
            <Panel title={t("anomalies.rules.title")}>
              <RuleCounts rules={comparison.rules} />
            </Panel>
            <Panel title={t("anomalies.scores.title")}>
              <ScoreDistribution bins={comparison.histogram} threshold={comparison.threshold} />
            </Panel>
          </div>
        </>
      )}

      {status?.model && (
        <Panel title={t("anomalies.model.title")}>
          <ModelPanel status={status} />
        </Panel>
      )}
    </main>
  );
}
