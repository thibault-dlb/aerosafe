/**
 * How a score is placed and written. A score of 99 and a score of 99.9 are very different (one
 * ordinary situation in a hundred, or in a thousand), yet nearly the same on a linear axis: the
 * axis counts the nines instead.
 */
export class ScoreScale {
  /** The top of the axis: 99.999. */
  static readonly TOP = 5;

  static readonly TICKS: readonly number[] = [0, 90, 99, 99.9, 99.99];

  /** From 0 (a score of 0) to `TOP`: 90 is 1, 99 is 2, 99.9 is 3. */
  static position(score: number): number {
    const rarer = 1 - Math.min(Math.max(score, 0), 100) / 100;
    return Math.min(ScoreScale.TOP, -Math.log10(Math.max(rarer, 10 ** -ScoreScale.TOP)));
  }

  /** A score with the decimals that matter, without trailing zeros: "99.95", "42". */
  static format(score: number, language: string): string {
    return score.toLocaleString(language, { maximumFractionDigits: score >= 99 ? 3 : 0 });
  }

  /** A score in a column of scores: always three decimals, so that they line up. */
  static column(score: number, language: string): string {
    return score.toLocaleString(language, { minimumFractionDigits: 3, maximumFractionDigits: 3 });
  }

  /** A share from 0 to 1 as a percentage. */
  static percent(share: number, language: string, digits = 0): string {
    return share.toLocaleString(language, { style: "percent", maximumFractionDigits: digits });
  }
}
