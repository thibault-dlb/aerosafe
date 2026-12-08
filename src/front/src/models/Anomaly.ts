import type { Verdict } from "@/models/Alert";

/** What explains an anomaly score most; the codes of `R_FACTEUR_ANOMALIE`. */
export type AnomalyFactor = "VERTICAL" | "SPEED" | "HEADING" | "PROFILE";

export interface DetectionModelJson {
  version: string;
  algorithm: string;
  data_from: string;
  data_to: string;
  windows: number;
  metrics: ModelMetricsJson;
}

/** JSON of `GET /v1/anomalies/model`. */
export interface AnomalyStatusJson {
  available: boolean;
  model: DetectionModelJson | null;
  /** The model of the slow aircraft. */
  slow_model?: DetectionModelJson | null;
  verdict_metrics: VerdictMetricsJson | null;
  threshold: number | null;
  rule_active: boolean;
}

/** Results measured on data the model never saw. A model may come without them. */
export interface ModelMetricsJson {
  false_alarms_per_hour?: { model: number; rules_r3_r5: number };
  mean_detection?: { model: number; rules_r3_r5: number };
  detection?: DetectionJson[];
  /** Of the model of the slow aircraft: share of ordinary windows that pass the threshold. */
  windows_above?: number;
  windows_above_with_the_airliner_model?: number;
}

export interface VerdictMetricsJson {
  accuracy_when_decided?: number;
  decided?: number;
  real_called_error?: number;
  /** The same figures, on slow aircraft. */
  slow_aircraft?: VerdictMetricsJson;
}

/** How often one kind of anomaly, added to real flights, is detected. */
export interface DetectionJson {
  kind: string;
  amount: number;
  seconds: number;
  model: number;
  rules_r3_r5: number;
}

export interface ScoreJson {
  at: string;
  score: number;
  factor: AnomalyFactor;
}

export interface FlightScoresJson {
  flight_id: string;
  threshold: number | null;
  items: ScoreJson[];
}

export interface RuleCountJson {
  rule_code: string;
  alerts: number;
  probable_errors: number;
  real: number;
  unsure: number;
}

export interface ComparisonJson {
  start: string;
  end: string;
  threshold: number | null;
  scored_windows: number;
  scored_aircraft: number;
  rules: RuleCountJson[];
  overlap: {
    tolerance_seconds: number;
    both: number;
    ai_only: number;
    rules_only: number;
    rules_only_errors: number;
  };
  histogram: { lower: number; upper: number; count: number }[];
  top: AnomalyJson[];
  /** The same, among the moments whose alert rests on consistent data. */
  top_consistent?: AnomalyJson[];
}

/** The most unusual moment of a flight, in the comparison. */
export interface AnomalyJson {
  aircraft_id: string;
  icao24: string;
  registration?: string | null;
  aircraft_type?: string | null;
  flight_id: string;
  at: string;
  score: number;
  factor: AnomalyFactor;
  /** The verdict on the data of the alert of `IA` raised at that moment, if any. */
  verdict?: Verdict | null;
}

/** JSON of `GET /v1/anomalies/alerts/{id}`. */
export interface AlertContextJson {
  alert_id: string;
  flight_id: string | null;
  threshold: number | null;
  score: ScoreJson | null;
  model: "AIRLINER" | "SLOW" | null;
  items: ScoreJson[];
}

/** A model that scores the traffic. */
export class DetectionModel {
  constructor(
    readonly version: string,
    readonly algorithm: string,
    readonly dataFrom: Date,
    readonly dataTo: Date,
    readonly windows: number,
    readonly metrics: ModelMetricsJson,
  ) {}
}

/** What the AI module is using, and how the rule `IA` is set. */
export class AnomalyStatus {
  constructor(
    readonly available: boolean,
    readonly model: DetectionModel | null,
    readonly verdictMetrics: VerdictMetricsJson | null,
    readonly threshold: number | null,
    readonly ruleActive: boolean,
    readonly slowModel: DetectionModel | null = null,
  ) {}

  static fromJson(json: AnomalyStatusJson): AnomalyStatus {
    const model = (given: DetectionModelJson | null | undefined) =>
      given
        ? new DetectionModel(
            given.version,
            given.algorithm,
            new Date(given.data_from),
            new Date(given.data_to),
            given.windows,
            given.metrics,
          )
        : null;
    return new AnomalyStatus(
      json.available,
      model(json.model),
      json.verdict_metrics,
      json.threshold,
      json.rule_active,
      model(json.slow_model),
    );
  }
}

/** The score of a flight at one instant: 0 to 100, the share of ordinary situations less unusual. */
export class ScorePoint {
  constructor(
    readonly at: Date,
    readonly score: number,
    readonly factor: AnomalyFactor,
  ) {}
}

export class FlightScores {
  constructor(
    readonly threshold: number | null,
    readonly points: ScorePoint[],
  ) {}

  static fromJson(json: FlightScoresJson): FlightScores {
    return new FlightScores(
      json.threshold,
      json.items.map((item) => new ScorePoint(new Date(item.at), item.score, item.factor)),
    );
  }
}

export interface ScoreBin {
  lower: number;
  upper: number;
  count: number;
}

/** The most unusual moment of one flight over the period. */
export class Anomaly {
  constructor(
    readonly aircraftId: string,
    readonly icao24: string,
    readonly flightId: string,
    readonly at: Date,
    readonly score: number,
    readonly factor: AnomalyFactor,
    readonly registration: string | null = null,
    readonly aircraftType: string | null = null,
    readonly verdict: Verdict | null = null,
  ) {}

  /** The registration when known, else the ICAO24 address. */
  get aircraftName(): string {
    return this.registration || this.icao24;
  }

  static fromJson(json: AnomalyJson): Anomaly {
    return new Anomaly(
      json.aircraft_id,
      json.icao24,
      json.flight_id,
      new Date(json.at),
      json.score,
      json.factor,
      json.registration ?? null,
      json.aircraft_type ?? null,
      json.verdict ?? null,
    );
  }
}

/** What the AI module saw around an alert: its flight and the scores of its aircraft. */
export class AlertContext {
  constructor(
    readonly flightId: string | null,
    readonly threshold: number | null,
    /** The score nearest the alert. */
    readonly score: ScorePoint | null,
    /** The model that gave it: the airliners' one or the slow aircraft's one. */
    readonly model: "AIRLINER" | "SLOW" | null,
    readonly points: ScorePoint[],
  ) {}

  static fromJson(json: AlertContextJson): AlertContext {
    const point = (item: ScoreJson) => new ScorePoint(new Date(item.at), item.score, item.factor);
    return new AlertContext(
      json.flight_id,
      json.threshold,
      json.score ? point(json.score) : null,
      json.model,
      json.items.map(point),
    );
  }
}

/** UC-07: the rules and the model over the same period and the same traffic. */
export class Comparison {
  constructor(
    readonly start: Date,
    readonly end: Date,
    readonly threshold: number | null,
    readonly scoredWindows: number,
    readonly scoredAircraft: number,
    readonly rules: RuleCountJson[],
    readonly toleranceSeconds: number,
    readonly both: number,
    readonly aiOnly: number,
    readonly rulesOnly: number,
    readonly rulesOnlyErrors: number,
    readonly histogram: ScoreBin[],
    readonly top: Anomaly[],
    /** The most unusual moments whose alert rests on consistent data. */
    readonly topConsistent: Anomaly[] = [],
  ) {}

  static fromJson(json: ComparisonJson): Comparison {
    return new Comparison(
      new Date(json.start),
      new Date(json.end),
      json.threshold,
      json.scored_windows,
      json.scored_aircraft,
      json.rules,
      json.overlap.tolerance_seconds,
      json.overlap.both,
      json.overlap.ai_only,
      json.overlap.rules_only,
      json.overlap.rules_only_errors,
      json.histogram,
      json.top.map((item) => Anomaly.fromJson(item)),
      (json.top_consistent ?? []).map((item) => Anomaly.fromJson(item)),
    );
  }

  /** The alerts of the rule `IA`, whether a movement rule saw the same situation or not. */
  get aiAlerts(): number {
    return this.both + this.aiOnly;
  }
}
