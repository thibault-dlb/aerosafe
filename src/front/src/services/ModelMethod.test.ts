import { describe, expect, it } from "vitest";

import { TranslationService } from "@/services/TranslationService";
import { PreferenceStore } from "@/services/PreferenceStore";

import { ModelMethod } from "./ModelMethod";

const translations = new TranslationService(new PreferenceStore(null));
const t = translations.t.bind(translations);

describe("ModelMethod", () => {
  it("names each member of the model in words", () => {
    const text = ModelMethod.describe(
      "mean of probabilistic forecaster 3 + probabilistic forecaster 6 + probabilistic autoencoder 4 + robust z-score, slow aircraft",
      t,
    );

    expect(text).toContain("30 dernières secondes");
    expect(text).toContain("60 dernières secondes");
    expect(text).toMatch(/^Moyenne/);
    expect(text?.split(" ; ")).toHaveLength(4);
  });

  it("gives up on a name it does not know", () => {
    expect(ModelMethod.describe("isolation forest", t)).toBeNull();
    expect(ModelMethod.describe("mean of something new", t)).toBeNull();
  });
});
