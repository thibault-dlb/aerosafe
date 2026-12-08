# Testing

Source: project sheet step 4 (unit tests, integration tests, component checks, fixes) and step 7 (test automation, continuous integration); specifications §IX.1 and §IX.2 for the rest.

The acceptance criteria CA-01 to CA-10, the functional acceptance record and the presence of the supervising teacher at acceptance come from the specifications only and are not in the project sheet.

## Tools

| Scope | Tests | Linting |
| --- | --- | --- |
| Python | pytest | ruff |
| Frontend unit | Vitest, Testing Library | ESLint |
| Frontend end to end | Playwright | ESLint |

Both unit test suites fail below 80% coverage. The CI tool is GitHub Actions, see [continuous integration](#continuous-integration).

| Command | Where | What it does |
| --- | --- | --- |
| `./run_tests.ps1` or `./run_tests.sh` | Repository root | Python test runner with a report per suite (4 workers by default). Runs the `unit` and `api` suites only, not the integration tests. Options: `-Local` / `--local`, `-Suite unit\|api` / `--suite unit\|api`, `-Verbose` / `--verbose`. Uses the API container when it runs, otherwise uv |
| `uv run pytest` | `src/api` | Python tests with coverage, including the integration tests, which need a migrated database reachable with the `DB_*` settings |
| `uv run pytest -m "not integration"` | `src/api` | Python tests without the integration tests, so without a database |
| `uv run ruff check .` | `src/api` | Python linting |
| `uv run alembic check` | `src/api` | Compares the models with the migrations; the database must be running |
| `pnpm test:unit` | `src/front` | Frontend unit tests with coverage |
| `pnpm lint` | `src/front` | Frontend linting |
| `pnpm typecheck` | `src/front` | TypeScript type check |
| `pnpm test:e2e` | `src/front` | End-to-end tests; the application must be running |

## Continuous integration

The repository is public, so GitHub-hosted runner minutes are free. Two workflows run in `.github/workflows/`.

`ci.yml` runs on every push to any branch, on every pull request to `develop` or `main`, every Monday at 05:00 UTC and on demand (Actions tab, "Run workflow"). A newer run on the same branch cancels the older one, except on `develop` and `main`, where every merge is checked.

| Job | Timeout | Steps |
| --- | --- | --- |
| `backend` | 20 min | Starts a PostGIS service container (same image as `docker-compose.yaml`), creates the database users with `docker/init-db.sh` and applies the migrations; then `uv run ruff check .`, `uv run ruff format --check .`, and `uv run pytest` with the 80% coverage threshold, integration tests included |
| `frontend` | 20 min | `pnpm lint`, `pnpm typecheck`, `pnpm test:unit` with the 80% coverage thresholds, then `pnpm build` |
| `stack` | 45 min | Builds and starts the containers with `.env.example` values, which applies the migrations; runs `alembic check`; downgrades every migration, upgrades again and reruns `alembic check`; runs the Playwright end-to-end tests against `http://localhost:8888` on Chromium, Firefox and WebKit, inside the official Playwright image of the lockfile's version (it carries the browsers and their system libraries, so nothing is installed through apt), with a 20-minute limit. On failure, it prints the container logs and keeps the Playwright report as an artifact for 7 days |
| `dependency-review` | 10 min | Pull requests only: fails when a pull request adds a dependency with a known vulnerability of high severity or more |

`codeql.yml` runs the CodeQL security analysis on Python, TypeScript and the workflows themselves, on pull requests, on pushes to `develop` and `main`, every Monday and on demand. Its results appear in the Security tab of the repository.

Locally, `pnpm test:e2e` runs on Chromium only; set `CI=1` to also run Firefox and WebKit, after `pnpm exec playwright install firefox webkit`. Before pushing, run `uv run ruff format .` from `src/api` so the formatting check passes.

The branch protection of `develop` and `main` requires the `backend`, `frontend`, `stack` and `dependency-review` jobs to pass before a pull request can be merged, on top of one approving review. The branch does not have to be up to date with its target before merging.

## Test levels

| Level | Scope |
| --- | --- |
| Unit | Priority on the business rules engine, flight statistics and trajectory reconstruction |
| Integration | API endpoints, database interactions and role checks. Tests that need the database carry the pytest marker `integration` and live in `src/api/tests/integration/`; each runs as the application user in a transaction rolled back at the end |
| Non-regression | The whole suite runs automatically on every code change through the CI/CD pipeline |
| Functional acceptance | Use cases UC-01 to UC-06 run in the presence of the supervising teacher |
| Deployment check | Install and launch on a clean environment using only the documentation provided |

## Test data

The tests never call OpenSky or adsb.fi. Each unit or integration test builds the observations it needs in code: an aircraft, a flight and a few reports at chosen times, altitudes, speeds and headings, so a scenario gives the same result on every run. The integration tests write them in a transaction rolled back at the end. The replay mode reads the trajectories of 2022 imported from the PRC Data Challenge 2024, the same on every run, see [historical data](historical-data.md).

## Business rule coverage

Each rule needs at least one triggering case and one non-triggering case.

| Rule | Triggering case | Non-triggering case |
| --- | --- | --- |
| R1 | A long silence (`TestLastContactRule` in `test_rules_delay.py`); in the database, an aircraft silent until it is heard again (`test_a_silent_aircraft_raises_r1_until_it_is_heard_again`) | A recent contact, a value equal to the threshold, an aircraft on the ground, an aircraft last placed near the edge of the area (`TestNearTheEdge`, `test_r1_says_nothing_about_an_aircraft_that_left_by_the_edge`) |
| R2 | An old position with a recent contact (`TestStalePositionRule`); in the database, the latest position read behind newer contacts (`test_r2_reads_the_latest_position_behind_newer_contacts`) | A recent position, an aircraft that never had a position, an aircraft near the edge |
| R3 | A steep climb, and a steep descent that keeps its minus sign (`TestAltitudeRateRule` in `test_rules_rates.py`); in the database, one alert per episode (`test_a_steep_climb_raises_r3_once_per_episode`) | A normal climb, a gentle descent, a gap outside the window of 10 to 300 s, an aircraft on the ground, a missing altitude, two reports of different flights |
| R4 | An abrupt deceleration (`TestSpeedRateRule`) | A gentle change of speed, a missing speed |
| R5 | A sharp turn (`TestHeadingRateRule`) | A turn across north, which is short, a slow aircraft, a missing heading or speed |

The unit tests are in `src/api/tests/unit/test_rules_delay.py` (R1, R2) and `src/api/tests/unit/test_rules_rates.py` (R3 to R5); the tests in the database are in `src/api/tests/integration/test_rules_engine.py`. The life of an alert (one per episode, end of the episode, a threshold changed by the Supervisor) is covered by `src/api/tests/unit/test_rules_engine.py` and the same integration file. The rule `IA` is covered by `src/api/tests/integration/test_anomaly_module.py`.

## Functional acceptance record

Each case is recorded with its expected and actual result. See [requirements](requirements.md) for the use cases.

| Use case | Expected result | Actual result |
| --- | --- | --- |
| UC-01: Search for and view an aircraft | The aircraft record is displayed | `e2e/aircraft.spec.ts` (with the API mocked); the API is covered by `tests/api/test_aircraft_routes.py` |
| UC-02: View a flight trajectory | The trajectory and statistics are displayed | `e2e/aircraft.spec.ts` opens the flight from the record; the API is covered by `tests/api/test_flights_routes.py` |
| UC-03: Detect an unusual situation and generate an alert | The alert is persisted and available to the Supervisor | `tests/integration/test_rules_engine.py` (alerts written in the database by the engine); `e2e/dashboard.spec.ts` shows them on the map |
| UC-04: Supervise and process alerts | The state of the alert is updated | `e2e/alerts.spec.ts` (with the API mocked); the API is covered by `tests/api/test_alerts_routes.py` and `tests/integration/test_alerts_service.py` |
| UC-05: Configure a business rule | The change applies at the next evaluation | `e2e/rules.spec.ts` (with the API mocked); `test_a_raised_threshold_applies_at_the_next_evaluation` in `tests/integration/test_rules_engine.py`; the API is covered by `tests/api/test_rules_routes.py` |
| UC-06: Authenticate and manage accounts | The user logs in; the Supervisor creates, modifies or deactivates accounts and assigns roles | `e2e/accounts.spec.ts` (with the API mocked); the API is covered by `tests/api/test_users_routes.py` |
| UC-07: Compare the rules and the AI (bonus) | Over a period, the alerts of the rules and the scores of the model are shown side by side, with the opinion of the module on the data; the details of an alert show the score around it | `e2e/anomalies.spec.ts` and `e2e/alerts.spec.ts` (with the API mocked); the API is covered by `tests/api/test_anomaly_routes.py`, `tests/api/test_alerts_routes.py` and `tests/integration/test_anomaly_module.py` |

## Acceptance criteria

The project is accepted when all of these are met.

| Ref. | Criterion | Status |
| --- | --- | --- |
| CA-01 | All priority E functional requirements (BF-01 to BF-12) are implemented and can be demonstrated | Met: see the [status](../README.md) and the acceptance record above |
| CA-02 | Authentication and role-based feature restriction are effective and verified | Met: `e2e/auth.spec.ts`, `tests/api/test_security.py` and the role checks of every route |
| CA-03 | OpenSky Network data is actually collected and persisted in PostgreSQL | Met: OpenSky and adsb.fi collections, `tests/integration/test_collection_store.py` |
| CA-04 | A trajectory is reconstructed and displayed correctly on a map from stored observations | Met: flight page and map of the dashboard |
| CA-05 | The five rules R1 to R5 are implemented and generate alerts in the format defined in §VI.1.6 | Met: see [business rule coverage](#business-rule-coverage) |
| CA-06 | The dashboard shows tracked aircraft and alerts, with filtering and detail views | Met: `e2e/dashboard.spec.ts` and `e2e/alerts.spec.ts` |
| CA-07 | The application starts fully through the documented container procedure, on a clean environment | Met: the `stack` job of the CI starts it on a new runner at every push |
| CA-08 | The CI pipeline runs without error and triggers the automated tests | Met: see [continuous integration](#continuous-integration) |
| CA-09 | The technical and functional documentation is complete and up to date for the delivered version | Met: the documentation is kept with the code and reviewed in each pull request |
| CA-10 | The demonstration runs with no blocking issue within the allotted time | Checked at the defence |
