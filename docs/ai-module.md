# AI module

Source: project sheet §7 (bonus: anomaly detection through machine learning, with an anomaly score compared with the rules), BF-15 and UC-07 of the [requirements](requirements.md). The supervising teacher said it counts in the grading (reported on 2026-11-20).

## What it does

1. **Scores how unusual a flight is**, from 0 to 100, on its last five minutes. The rule `IA` raises an alert above its threshold, so these alerts live with those of R1 to R5: same episodes, same page, same processing.
2. **Says whether the data behind an alert can be trusted.** For alerts of movement (R3, R4, R5 and `IA`), a classifier says whether the reports look like a *measurement error* or like something the aircraft really did.
3. **Compares the two approaches** for the Supervisor, on the same traffic (UC-07, page *Anomalies*).

The module never hides or removes an alert: it adds a score and an opinion. The rules R1 to R5 work as before, also when no model is loaded or when it fails.

## Why this approach

No flight of the history is labelled as anomalous, so the score is learnt **without labels**: models learn what ordinary flights look like, and what they cannot rebuild or foresee is unusual. The errors of measurement, on the other hand, can be reproduced: they are added to real flights, which gives labelled examples for the classifier.

## Data

The traffic of 2022 imported for the replay ([historical data](historical-data.md)): 318,623 flights over France.

| Use | Flights |
| --- | --- |
| Training | January to July and September to December, 19 flights in 20 |
| Calibration of the scores | The same months, the remaining 1 flight in 20 |
| Choice of the detector | August, never used for the training |
| Confirmation of the figures | The flights kept aside in February, April, June, September, October and December, which played no part in the training or the choice |

## From reports to windows

The sources report at different rates (1 s in the history, 5 s for adsb.fi, 30 s for OpenSky). `services/anomaly/features.py` turns them into the same thing, for training and in the application alike.

1. **Cleaning.** A value that no aircraft can have reached since the previous report is removed (for example an altitude of 914 m between two reports at 11,575 m). A report that leaves and comes straight back is removed too. When several reports in a row agree on a new level, it is accepted and no window spans the jump.
2. **Resampling** on a grid of 10 s over 5 minutes, ending at the latest report. A window is dropped when a gap exceeds 60 s.
3. **Three series** of 30 values: vertical rate, acceleration (ground speed) and turn rate; plus the current altitude and speed.

## The anomaly model

The model combines three small neural networks (337,000 parameters in all). Each one also announces **how sure it is** of every value, so that a deviation counts against what was to be expected there: little in a level cruise, more in a turning approach.

- two **forecasters** guess the last minute and the last two minutes of a window from what came before; they see sudden changes;
- an **autoencoder** squeezes the window into four numbers and rebuilds it; it sees odd shapes that last, such as swings.

Their errors are averaged, each divided by its own usual extreme, then turned into a **score**: the share of the ordinary windows kept aside that are less unusual than this one. A score of 99.9 means "one ordinary window in a thousand is as unusual". The **factor** (vertical, speed, heading or the whole profile) says what the networks failed to explain.

## Which flights are scored

The history only holds airliners. Run on live adsb.fi traffic, the first version of the module raised far too much: **about 5% of its scores were above 99.9**, where about 0.1% are expected. Airliners behaved as expected (0.06%); all the excess came from light aircraft and helicopters, whose ordinary flying (circuits, hovering, tight slow turns) the model had never seen.

So the module only scores what it knows: a flight is scored when its ground speed went above **90 m/s** (175 knots) for at least a tenth of the last five minutes. No aircraft type is needed, so this works with every source. On a sample of live adsb.fi scores, everything under this limit was a light aircraft or a helicopter, and an airliner slowing down to land is still scored. Rules R1 to R5 still apply to every aircraft.

### Measured on live traffic

In the running stack, over five minutes of adsb.fi on 2026-12-07 (4,706 scores of 514 aircraft):

| Measure | Result |
| --- | --- |
| Scores of 99.9 or more | 0.13% (about 0.1% expected) |
| Alerts raised | 4 for `IA`, 78 for R4, 35 for R5 |
| Collection cycle with its evaluation, every 5 s | 1.65 s on average, 2.63 s at most (0.9 s on average without the module) |
| Errors | None |

Over 36 minutes that day, while builds and test suites also ran on the same computer, some cycles took up to 4.9 s and one 5.5 s. The cause of these peaks has not been isolated: on a busy machine, the margin under the 5 s period is thin.

## Measurement error or real situation

`services/anomaly/evidence.py` reads the reports around the instant of the alert and measures clues: does the jump come back, does it last, does the movement go on, does the reported speed and heading agree with the distance covered on the map, are some values physically impossible. A small network gives the probability of a measurement error.

| Probability | Verdict |
| --- | --- |
| 0.8 or more | Probable measurement error (`ERROR`) |
| 0.2 or less | Consistent data (`REAL`) |
| Between | Undecided (`UNSURE`) |

An alert is judged when it is raised, with the reports known then, and again 60 s later with what followed.

R3 to R5 compare two close reports, so their alert is judged at its own instant. A score of `IA` covers 5 minutes of flight, and what made it can be anywhere in them: the verdict is given on the sharpest change of those minutes, once the impossible values are removed. Judged at the instant of the alert, a wrong speed sent at take-off was already out of sight when the first score came, 5 minutes later: on a day of live traffic, 36% of the sharpest changes were more than 2 minutes older than their alert.

## Results

Measured on August 2022. The anomalies are added to real, untouched flights; the model and rules R3 to R5 are compared **at the same rate of false alarms** on untouched flights.

### Choosing the detector

About thirty detectors were compared. Sixteen kinds of anomaly are added to untouched flights; each detector gets the threshold that gives it **as many false alarms as rules R3 to R5**, and the share of the anomalies it sees is counted. On August, with reports every 5 s:

| Detector | Anomalies seen (mean) |
| --- | --- |
| Rules R3 to R5 | 20.0% |
| Statistics of the window compared with their usual values | 17.9% |
| Autoencoders | 14% to 21% |
| Forecasters | 12% to 24% |
| Probabilistic autoencoder | 24.8% |
| Probabilistic forecasters | 43% to 50% |
| **Chosen: two probabilistic forecasters and the probabilistic autoencoder** | **54.9%** |

Announcing the uncertainty is what makes the difference: without it, one badly predicted but ordinary turn weighs as much as a real anomaly. An isolation forest, a PCA, larger autoencoders and windows of three minutes were tried first and did worse.

### What the chosen model sees

Choosing among thirty detectors on August flatters the winner, so its figures were measured again on flights that played no part in the choice. At the same number of false alarms (0.017 per hour of flight):

| Anomaly added | Duration | Model | Rules R3 to R5 |
| --- | --- | --- | --- |
| Descent at 12 m/s | 60 s | 8% | 1% |
| Descent at 20 m/s | 60 s | 34% | 5% |
| Descent at 35 m/s | 60 s | 62% | **91%** |
| Climb at 20 m/s | 60 s | 58% | 8% |
| Deceleration of 0.6 m/s² | 60 s | 3% | 0% |
| Deceleration of 1.5 m/s² | 40 s | 61% | 4% |
| Deceleration of 3 m/s² | 30 s | 59% | **99%** |
| Acceleration of 1.5 m/s² | 40 s | 56% | 1% |
| Turn at 2 °/s | 90 s | 39% | 0% |
| Turn at 4 °/s | 60 s | 77% | 1% |
| Turn at 7 °/s | 30 s | 72% | **99%** |
| Turn at 3 °/s | 240 s | 62% | 2% |
| Zigzag of ±10° | 240 s | 6% | 0% |
| Zigzag of ±25° | 240 s | 47% | 0% |
| Altitude swings of ±60 m | 240 s | 23% | 0% |
| Altitude swings of ±200 m | 240 s | 17% | 3% |
| **Mean** | | **42.7%** | **19.8%** |

The two approaches **complete each other**: the rules catch the large and sudden changes better, the model catches the moderate ones and the odd shapes that the rules do not see at all. This is why the application keeps both.

The runner-up (one forecaster and the autoencoder) did a little better on this second measure (45.5%) but saw far fewer descents. The choice made on August was kept, otherwise the second measure would no longer be independent.

### At the threshold of the application

The figures above compare at equal false alarms. In the application, the rule `IA` has its own threshold, 99.9 by default, which the Supervisor can change. On August:

| Threshold | Alerts per hour of untouched flight (5 s) | Anomalies seen (5 s) | Alerts per hour (30 s) | Anomalies seen (30 s) |
| --- | --- | --- | --- | --- |
| **99.9** | 0.097 | 73.9% | 0.164 | 65.1% |
| 99.95 | 0.055 | 64.1% | 0.103 | 55.7% |
| 99.97 | 0.036 | 55.2% | 0.075 | 47.2% |
| 99.99 | 0.013 | 23.8% | 0.025 | 16.8% |

Of the alerts raised on untouched flights at 99.9, the classifier below judges 42% to be measurement errors, 34% consistent data and leaves 24% undecided (61%, 10% and 29% with reports every 30 s).

### Measurement error or real situation

50,001 cases: errors of measurement and real manoeuvres added to flights of August.

| Measure | Result |
| --- | --- |
| Right answers, taking 0.5 as the limit | 95.7% |
| Cases where a verdict is given (`ERROR` or `REAL`) | 91.1% |
| Right verdicts among them | 99.1% |
| Real situation called an error | 0.7% |
| Error called a real situation | 1.0% |
| For comparison: physical limits alone | 79.9% |
| For comparison: gradient boosting (scikit-learn) | 95.9% |

It depends mostly on how often the aircraft reports, and on whether what followed is known:

| Reports every | Moment | Verdict given | Right among them |
| --- | --- | --- | --- |
| 1 s | When it happens | 98.6% | 99.7% |
| 5 s | When it happens | 94.9% | 98.9% |
| 5 s | 60 s later | 98.9% | 99.6% |
| 30 s | When it happens | 34.8% | 94.8% |
| 30 s | 60 s later | 82.0% | 97.0% |

On the triggers that rules R3 to R5 really give on August, with reports every 5 s:

| Rule | Triggers | Judged a measurement error | Judged consistent | Undecided |
| --- | --- | --- | --- | --- |
| R3 (altitude) | 3,363 | 90.6% | 1.1% | 8.3% |
| R4 (speed) | 559 | 25.9% | 64.8% | 9.3% |
| R5 (heading) | 79 | 87.3% | 0.0% | 12.7% |

Nobody knows the truth for these real triggers: the table says what the classifier thinks of them, not how often it is right. It does suggest that most R3 triggers of this history come from wrong altitudes.

## Limits

- **No real anomaly is labelled.** The figures say how the model does on anomalies we designed; they do not say how often it is right in real life, nor that an "untouched" flight held nothing unusual.
- The error classifier is measured on errors we added. On the real alerts of the history, nobody knows the truth.
- The module sees movements only: lost contact (R1) and missing position (R2) stay the business of the rules.
- Light aircraft, helicopters and slow flight are not scored. The verdict on the data of their R3 to R5 alerts is given, but it was learnt on airliners.
- Small, slow deviations are mostly missed, by the model and by the rules.
- With reports every 30 s (OpenSky), less is seen: at equal false alarms the model does no better than the rules on average (14.0% against 13.7%). With the OpenSky profile that collects every 120 s, flights are not scored.
- Ground speed includes the wind, and the history has no flight on the ground: aircraft on the ground are not scored.
- The comparison reads every score of the period: on the development computer, about 4 s for a day of full adsb.fi traffic (2 million scores, about 550 MB), and proportionally longer for a week.

## In the application

| Element | Where |
| --- | --- |
| Scoring and verdicts, inside the evaluation of the rules | `services/anomaly/scorer.py`, `judge.py`; hooks in `services/rules/engine.py` |
| Rule `IA`, threshold editable by the Supervisor | `services/anomaly/rule.py`, migration `0072` |
| API of the comparison | `/api/v1/anomalies`, see [API](api.md#anomalies-apiv1anomalies) |
| Tables | `MODELE_DETECTION`, `SCORE_ANOMALIE`, `R_FACTEUR_ANOMALIE`, `R_VERDICT_MESURE`, see [data model](data-model.md) |
| Trained models | `services/anomaly/trained/`: a description in JSON and its arrays, checked with SHA-256. No pickle: loading a model runs no code |

A flight is scored at most every 30 s. The application applies the models with NumPy only: PyTorch is needed to train them, not to run them.

| Setting | Default | Meaning |
| --- | --- | --- |
| `ANOMALY_ENABLED` | `true` | Turns the module on |
| `ANOMALY_MODEL_DIR` | `services/anomaly/trained` | Where the trained models are |
| `ANOMALY_SCORING_PERIOD_SECONDS` | `30` | Least time between two scores of a flight |

## Training it again

The scripts of `scripts/ai/` declare their own dependencies, so `uv run` is enough. They need the history imported in the database, and train much faster with an NVIDIA card: about ten minutes for the comparison and a few for the export on an RTX 2070 Super, with 1.4 million training windows. They need about 6 GB of free memory.

```bash
uv run scripts/ai/extract_flights.py              # one point every 5 s, to data/ai/tracks
uv run scripts/ai/extract_flights.py --sample 20  # one flight in 20 at 1 s, to data/ai/fine
uv run scripts/ai/lab.py --per-flight 6 --windows 1500000    # compares the detectors on August
uv run scripts/ai/lab.py --per-flight 6 --windows 1500000 \
    --only "<name>" --confirm 2 4 6 9 10 12                  # the figures of the chosen one
uv run scripts/ai/export_model.py --detector "<name>" \
    --report data/ai/reports/lab-10x30-confirm.json          # writes the model of the application
uv run scripts/ai/verdict_lab.py                             # trains and writes the error classifier
```

`extract_flights.py --live` archives the reports collected live, before the adsb.fi ones are purged. The extracted data stays in `data/`, which is never committed.
