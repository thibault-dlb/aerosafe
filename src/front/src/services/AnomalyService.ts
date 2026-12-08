import {
  AlertContext,
  type AlertContextJson,
  AnomalyStatus,
  type AnomalyStatusJson,
  Comparison,
  type ComparisonJson,
  FlightScores,
  type FlightScoresJson,
} from "@/models/Anomaly";
import { ApiClient } from "@/services/ApiClient";
import { DataModeService } from "@/services/DataModeService";

/**
 * Calls the endpoints of the AI module (BF-15, UC-07), for a Supervisor. The scores and the
 * comparison follow the data mode: in a replay they stop at the simulated instant.
 */
export class AnomalyService {
  constructor(
    private readonly client: ApiClient = new ApiClient(),
    private readonly modes: DataModeService = new DataModeService(),
  ) {}

  async status(): Promise<AnomalyStatus> {
    return AnomalyStatus.fromJson(await this.client.get<AnomalyStatusJson>("/v1/anomalies/model"));
  }

  /** The comparison of the last `hours`, counted back from now or from the simulated instant. */
  async comparison(hours: number): Promise<Comparison> {
    const query = this.modes.withSource(`?hours=${hours}`);
    return Comparison.fromJson(await this.client.get<ComparisonJson>(`/v1/anomalies/comparison${query}`));
  }

  /** The flight of an alert and the scores of its aircraft around it. */
  async alertContext(alertId: string): Promise<AlertContext> {
    const query = this.modes.withSource("");
    return AlertContext.fromJson(
      await this.client.get<AlertContextJson>(`/v1/anomalies/alerts/${encodeURIComponent(alertId)}${query}`),
    );
  }

  async flightScores(flightId: string): Promise<FlightScores> {
    const query = this.modes.withSource(`?flight=${encodeURIComponent(flightId)}`);
    return FlightScores.fromJson(await this.client.get<FlightScoresJson>(`/v1/anomalies/scores${query}`));
  }
}
