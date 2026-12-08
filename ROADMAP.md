# Roadmap

Source: [project sheet](Fiche_projet_AeroSafe_IPSA.pdf) §9 and §10, the only source of truth. Last updated: 2026-12-08.

Anything flagged `Not in the project sheet` comes from the specifications and is not binding. See [open points](docs/open-points.md).

The work is shared between the five group members in [team work split](docs/team-split.md).

## Current status

- The project sheet defines nine steps and three deliverables. It sets no milestones and no dates, and the team confirmed that no milestones apply.
- The shared foundation is merged into `develop` (pull request #11): the container stack, the test tooling, the database models and migrations, and empty routes and pages for each work package.
- Merged into `develop` since: the aircraft lookup (#14), the collection (#16, #17), the authentication API (#18), the rules engine with the alerts (#19), the frontend choices (#21), more API tests (#22), the brand identity (#23, logo, colour themes and fonts in `docs/brand/`) and a fix for a flaky alerts test (#24).
- The interface is built: every page of the application exists, is styled and is translated (French by default, English switch). The home, log in and sign up pages are public; every other page needs a login, and the logged in pages live in a shell with a side bar and a top bar (with a 404 page). The alert and rule pages, the aircraft and flight pages (with the flight statistics), the accounts page and the account page (with the API of the accounts) and the dashboard (figures, active alerts, chart of alerts per rule, state of the collection, with its API) are done. The shared elements of the pages (notifications, dialog, criticality marks, rule pictograms, units, oriented map markers) are in place. The interface has a single dark theme (the light theme was dropped on 2026-11-15, D-21). The dashboard map is drawn by the application (no tile), moves every aircraft smoothly, follows one aircraft, and a click on an alert centres the map on its aircraft before opening it in the alerts page. The historical replay works end to end (D-20): a shared simulated clock in the API, the rules R3 to R5 on the replayed traffic, a Live / Replay switch in the top bar and a small floating player at the bottom of the application pages; the home page has none. Ground speeds are in km/h by default, and the vertical rate of R3 keeps its sign (D-22). See [team work split](docs/team-split.md#interface).
- Step 2 (design) is validated with the supervising teacher: the UML diagrams, the thresholds of rules R1 to R5, the answers to the ambiguities A-01 to A-04 and every team decision of 2026-11-03 and 2026-11-09.
- The CI pipeline runs on GitHub Actions on every push (step 7): lint, formatting, tests with the 80% coverage threshold, production build, Docker stack, migration round trip, end-to-end tests on three browsers, a dependency review on pull requests and CodeQL (Python, TypeScript and the workflows). Deployment is not started.
- Pull requests #40 and #41 (documentation and known issues, 2026-11-20) and #42 (the adsb.fi collection, the live preview and the browser recording, 2026-12-01) were merged into `develop`. Pull request #43 brought `develop` into `main` on 2026-12-01, after #44 (the findings of the reviews, the CI and the database audit). On 2026-12-08, #46 (the AI module), #47 (a fix of the landing position on the map) and #48 (the completed documentation) were merged into `develop`, and #49 brought `develop` into `main`. No pull request or issue is open on 2026-12-08, and no Git tag exists yet.
- Each member uses their own OpenSky account and OAuth2 API client (4 000 credits a day for a registered account). A test on 2026-11-20, without a database, ran the real token provider, OpenSky client and normaliser on the Île-de-France area: the token was obtained and 78 state vectors were read and cleaned, none rejected. The collection has since run end to end in the Docker stack: storage of the observations, flights, scheduler and dashboard. `COLLECTION_OPENSKY_ENABLED` stays `false` by default.
- Since 2026-11-20 (D-23, branch `feat/adsbfi-collection`) the adsb.fi open data API is collected in parallel with OpenSky, every 5 s over 250 NM around Paris, and the interface switches between OpenSky, adsb.fi and the replay. A test without a database read about 760 aircraft per answer. It has since run end to end in the stack: over 24 hours on 2026-12-08, 17 265 cycles took 1.06 s on average and 1.64 s for 95% of them, with up to 727 aircraft and the AI module on. See [data sources](docs/data-sources.md).
- A source whose collection is off no longer leaves the dashboard empty (2026-11-22 and 2026-12-01): the API reads its traffic on demand without storing it (a live preview), and the browser records that traffic in IndexedDB for two hours, which feeds the altitude profile of a followed aircraft and the aircraft pages. The dashboard also has a button that opens the record of the followed aircraft.
- Hardening of 2026-12-01 (#44): a stolen access token no longer survives a password change (migration `0062`), the default administrator must choose a password at the first sign-in (`0063`), the login throttle also limits an address, the last Supervisor is protected against two simultaneous changes, the rules query reads the latest observation of each aircraft by index (about five times faster), the purge keeps the observations of open flights, and the three `ID_SOURCE_DONNEE` columns lost their default (`0064` to `0066`). The API no longer reloads by default and PostgreSQL is published on `127.0.0.1` only. The three major points of the database audit (one row per point, physical purge of adsb.fi, edited migrations) are intentional.
- Not done: a public server and the continuous deployment. The deployment on one server and its monitoring are documented in [installation](docs/installation.md#deploying-on-a-server). The [AI module](docs/ai-module.md) (bonus, counts in the grading) is built.
- Answers of the supervising teacher, reported on 2026-11-20: automated collection with OpenSky needs no licence (V-01), no anonymisation is needed at the defence, the decisions of 2026-11-14 and 2026-11-15 on the dashboard and the accounts, D-22 and the replay are confirmed, only the project sheet is binding (the delivery details of the specifications apply), the AI module counts in the grading and the repository needs no licence. See [open points](docs/open-points.md).
- The repository is public since 2026-11-09, with the agreement of the supervising teacher.

## Steps

| # | Step | Tasks (project sheet) | Status |
| --- | --- | --- | --- |
| 1 | Analysis and specification | Analyse requirements, identify actors and use cases, define features and business rules | Done; the ambiguities of the sheet are settled and confirmed by the supervising teacher |
| 2 | Design | UML modelling, software architecture, database design, module organisation, technology choices | Done: technology choices, repository layout, UML diagrams, data model and rule thresholds validated with the supervising teacher; migrations written; interface design decided (D-19) |
| 3 | Development | Web application, interface, authentication and role management, alert system | Done for the required features: collection, flights, aircraft lookup, authentication and roles, accounts, rules R1 to R5 and alerts, dashboard, replay, and every interface page (see [team work split](docs/team-split.md#interface)). Both live collections have run end to end in the stack, and the AI module (bonus) is built |
| 4 | Testing and quality | Unit tests, integration tests, component checks, fixes and code improvements | Done: pytest (unit, API and integration), Vitest and Playwright suites exist for every work package and run in CI with an 80% coverage threshold; the test data, the cases of R1 to R5, the functional acceptance record and the acceptance criteria are in [testing](docs/testing.md) |
| 5 | Documentation and evolution | Technical and functional documentation, maintenance, evolution, new features including AI | Done: the requirements, business rules, data model, architecture, API, installation (environments, deployment, monitoring, troubleshooting), user guide, testing, dependencies, historical data and [AI module](docs/ai-module.md) are written and kept with the code |
| 6 | Code and version management | Git, branch management, version management | In place: Git, branching strategy, pull requests |
| 7 | Automation and integration | Test automation, continuous integration, CI/CD pipeline | In progress: CI on GitHub Actions on every push (lint, formatting, tests, build, Docker stack, migration round trip, end-to-end tests on three browsers, CodeQL); continuous deployment not started |
| 8 | Containers and environments | Docker, development and deployment environments | In place: Docker Compose starts PostGIS, the API, the front and the Nginx gateway from one command; the deployment on one server is documented in [installation](docs/installation.md#environments) |
| 9 | Deployment and monitoring | Prepare deployment, deploy, check and monitor operation | Prepared: procedure for one server with Docker Compose and monitoring by the health checks, the dashboard and the logs; no public server |

## Milestones

The project sheet defines no milestone. The specifications (§IV.1) list J1 to J4 with every due date "to be defined"; the team confirmed on 2026-11-12 that no milestone applies, so only the nine steps and the three deliverables below structure the work.

## Next actions

From the project sheet:

- [x] Validate the UML diagrams drafted in `docs/uml/` (step 2, deliverable 1) and confirm the [team decisions](docs/open-points.md) with the supervising teacher (2026-11-12)
- [x] Formalise the data model and the database design (step 2): relational schema, integrity constraints, indexes
- [x] Validate the proposed thresholds and calculations of rules R1 to R5 in [business rules](docs/business-rules.md) (§6: "second stage"; see D-04) (2026-11-12)
- [x] Choose the mapping library and the CI/CD tool using a written justification (Leaflet without its React wrapper, GitHub Actions)
- [x] Set up the CI pipeline with GitHub Actions (step 7)
- [x] Make the `backend`, `frontend`, `stack` and `dependency-review` CI jobs required to merge into `develop` and `main` (2026-11-09)
- [x] Confirm with the supervising teacher the team's answers to the ambiguities of the sheet (A-01 to A-04 in [open points](docs/open-points.md)) (2026-11-12)
- [x] Decide the interface design (D-19): logo, colour themes and fonts in [brand guidelines](docs/brand/brand-guidelines.md), and the other choices of [technology choices](docs/technology-choices.md#interface-design)
- [x] Replay the historical traffic (D-20): the replay clock, the rules on replayed traffic, the source of the data in the API, the Live / Replay switch in the top bar and the floating replay player (Thibault), and every page translated in French and English
- [x] Finish the interface: the styles and the home page (Thibault), log in, sign up and accounts (Louis-Amaury), the dashboard (Jules), then the design applied to every page (see [team work split](docs/team-split.md#interface))
- [x] Read the OpenSky terms of use (see [OpenSky Network](docs/opensky.md))
- [x] Register an OpenSky account and create its OAuth2 API client, each member with their own (quotas are documented in [architecture](docs/architecture.md)); the token and the reading of the Île-de-France area were checked on 2026-11-20
- [ ] Confirm with the supervising teacher the use of adsb.fi (V-04) and the decision D-23 (two live sources, a week of adsb.fi observations)
- [x] Run both collections end to end in the stack, and measure the time of an adsb.fi cycle (store, rules, purge) with about 700 aircraft: it must stay well under 5 s. Measured on 2026-12-08 over 24 hours: 17 265 adsb.fi cycles, 1.06 s on average and 1.64 s for 95% of them, up to 727 aircraft, with the AI module on
- [x] Run the live collection end to end in the Docker stack with an OpenSky account: storage of the observations, flights, scheduler and dashboard (needs Docker on the machine that runs it)
- [x] Confirm with the supervising teacher the decisions of 2026-11-14 and 2026-11-15 (the dashboard open to a User, the accounts created by a Supervisor, D-22), the replay and V-01 (automated collection and operational use of OpenSky); answers reported on 2026-11-20, see [open points](docs/open-points.md). The estimated position of an aircraft is the team's own choice
- [x] Fill in the test data, the test cases of R1 to R5 and the functional acceptance record in [testing](docs/testing.md)
- [x] The deployment environment (step 8) and the monitoring (step 9): deployment on one server with Docker Compose, health checks, dashboard and logs, see [installation](docs/installation.md#deploying-on-a-server). A public server and the continuous deployment (step 7) are left out: the team's own choice, the demonstration runs on a computer of the team
- [ ] Decide the version numbering scheme (D-13) and tag the version submitted for evaluation
- [x] AI module (bonus, BF-15 and UC-07), which counts in the grading: anomaly score, verdict on measurement errors and comparison with the rules, see [AI module](docs/ai-module.md)
- [ ] Assemble deliverables 1 and 3 (see below)

Repository housekeeping:

- [x] Lock `develop` on GitHub so that changes only arrive through pull requests approved by Thibault (`develop` and `main` are protected; `CODEOWNERS` names Thibault)

Not in the project sheet:

- [x] Whether milestone dates exist, and whether J1 to J4 apply: no milestone applies (2026-11-12)
- [x] Give the supervising teacher access to the repository (specifications §VIII.2): it is public since 2026-11-09

## Deliverables

| Deliverable | Content (project sheet §10) | Format |
| --- | --- | --- |
| 1. Specifications and design | Context and objectives, functional and non-functional requirements, user profiles, features, business rules, UML diagrams, application architecture, data model, technology choices | Written document |
| 2. Application and demonstration | Working AeroSafe application showing its main modules and how they interact | Demonstration, 10 minutes |
| 3. Presentation and methodology | Project, working methods, group organisation, design, technology choices, versions and evolution, features developed, Software Engineering and DevOps aspects | Presentation, 20 minutes per group |

## Delivery details (not in the project sheet)

The specifications add the following. The supervising teacher confirmed on 2026-11-20 (reported) that these delivery details apply, while only the project sheet is binding for the rest.

Deliverable 2 also includes:

- the complete Git repository, with contribution history and branching strategy
- the container files used to launch the application
- the CI pipeline configuration
- the automated test suites and their execution results
- the technical documentation (installation, configuration, architecture, API) and functional documentation (user guide by profile)

| Item | Format |
| --- | --- |
| Written documents | PDF, submitted through the channel set by the supervising teacher, named `AeroSafe_<Deliverable>_<Group>_<Version>` |
| Source code | Git repository accessible to the supervising teacher, with a README describing installation and launch |
| Application | Runs through containers, from a single documented command, on a machine with no prior setup |
| Technical documentation | In the repository as Markdown, and/or generated automatically for the API |
| Presentation | PDF or presentation file, submitted before the defence |
| Demonstration | In person, on a prepared scenario covering the essential features, within 10 minutes |

Each deliverable has a version number and a date. The version submitted for evaluation is a specific commit identified by a Git tag. All deliverables must be submitted before the defence date set by the supervising teacher.
