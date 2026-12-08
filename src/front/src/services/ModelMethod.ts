import type { TranslationKey } from "@/i18n/fr";

type Translate = (key: TranslationKey, values?: Record<string, string | number>) => string;

/** Seconds between two steps of a window: the models of the application read one every 10 s. */
const STEP_SECONDS = 10;

/**
 * The method of a model in words, from the name its training gave it, such as
 * "mean of probabilistic forecaster 6 + probabilistic autoencoder 4, slow aircraft".
 * `null` for a name it does not know: the page then shows the name as it is.
 */
export class ModelMethod {
  static describe(algorithm: string, t: Translate): string | null {
    const match = /^(mean|max) of (.+?)(, slow aircraft)?$/.exec(algorithm.trim());
    if (!match) return null;
    const parts: string[] = [];
    for (const member of match[2].split(" + ")) {
      const forecaster = /^probabilistic forecaster (\d+)( top\d+)?$/.exec(member);
      if (forecaster) {
        parts.push(t("anomalies.method.forecaster", { seconds: Number(forecaster[1]) * STEP_SECONDS }));
      } else if (/^probabilistic autoencoder \d+( top\d+)?$/.test(member)) {
        parts.push(t("anomalies.method.autoencoder"));
      } else if (member === "robust z-score") {
        parts.push(t("anomalies.method.statistics"));
      } else {
        return null;
      }
    }
    return t(match[1] === "mean" ? "anomalies.method.mean" : "anomalies.method.max", { parts: parts.join(" ; ") });
  }
}
