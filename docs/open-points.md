# Open points

Items the reference documents do not settle. The [project sheet](../Fiche_projet_AeroSafe_IPSA.pdf) is the only source of truth. Nothing here has been decided on the team's behalf. Last updated: 2026-11-20.

## Pending decisions

| ID | Topic | Status |
| --- | --- | --- |
| D-01 | Mapping library | Leaflet, decided on 2026-11-03 and scored against the grid in [technology choices](technology-choices.md#mapping-library-leaflet). The `react-leaflet` wrapper is under the Hippocratic License 2.1, which is not an open-source licence, so Leaflet is used directly through `MapService` |
| D-04 | Thresholds, units and calculations of rules R1 to R5 | The sheet defers them to "a second stage" (§6). Values set in [business rules](business-rules.md) and built. The Supervisor changes a threshold from the *Règles* page (UC-05), so a value asked for at the defence needs no code change |
| D-14 | Machine learning library (bonus) | Decided on 2026-12-07: PyTorch to train, NumPy in the application, scored in [technology choices](technology-choices.md#ai-libraries-pytorch-to-train-numpy-to-run) |

Decided on 2026-11-03 and moved to [Team decisions](#team-decisions-pending-confirmation): D-02, D-05, D-06. D-01 is decided too but stays here until the licence of the wrapper is settled.

## Ambiguities in the project sheet

| ID | Topic | What the sheet says | Question |
| --- | --- | --- | --- |
| A-01 | R1 and R2 overlap | R1: "too long a delay since the last contact"; R2: "a position that has become too old" (§6) | Settled by the team: R1 is the time since the last message, R2 the age of the last position (confirmed with the teacher on 2026-11-12) |
| A-02 | Scope of the Supervisor | Supervises aircraft, business rules and alerts through a Dashboard (§3) | Settled by the team: thresholds, alert processing and account management (confirmed with the teacher on 2026-11-12) |
| A-03 | Mandatory alert fields | An alert "may contain" the aircraft, rule, date and time, criticality (optional), observed value, threshold and message (§6) | Settled by the team: aircraft, rule, date and time, message are mandatory |
| A-04 | Dashboard and flight statistics | Both are named (§2, §5) and neither is described | Settled by the team, see [business rules](business-rules.md#dashboard-a-04-team-decision) |
| A-05 | PostgreSQL | "A database such as PostgreSQL" (§4) | PostgreSQL is an example, not a requirement. The team chose PostgreSQL 17 |
| A-06 | Authentication | Step 3 lists "authentication and role management" among the development tasks | Closed: the team builds authentication in the API instead of using Keycloak |

## Repository decisions

Decisions that belong to the team and do not come from the sheet.

| ID | Topic | Status |
| --- | --- | --- |
| D-09 | Allocation of work among group members | Postponed. The sheet only requires the presentation to cover "group organisation" (deliverable 3) |
| D-13 | Commit scopes and version numbering scheme | Postponed |
| D-15 | Two naming styles in the database guide | Decided on 2026-11-03: technical columns and the audit table use the English names (`created_at`, `updated_at`, `deleted_at`, `is_active`, `audit_logs`); business columns keep the prefixed French names. See [database conventions](database-conventions.md) |
| D-16 | French names versus the English rule | The guide requires French names and French `COMMENT ON` text; the project rule is English. `CLAUDE.md` records French database objects as the only exception |
| D-17 | Table for users | Decided on 2026-11-03: `UTILISATEUR`, a business table. Not `W_`, which the guide reserves for temporary or import tables |
| D-18 | Storage of positions | Decided on 2026-11-03: PostGIS `geometry` column. Its exact name is set in the logical schema |
| D-19 | Interface design | Decided on 2026-11-12: plain CSS with CSS modules, the dark theme and the fonts of the [brand guidelines](brand/brand-guidelines.md) (the light theme was dropped on 2026-11-15), French by default with an English switch, responsive. See [technology choices](technology-choices.md#interface-design) |
| D-20 | Historical replay mode | Decided on 2026-11-13, reopening D-05: next to the live collection, the application can replay the historical traffic of the PRC Data Challenge 2024 dataset (the year 2022 over France and 100 km), imported into PostgreSQL. A shared simulated clock (start, pause, speed ×1, ×10 or ×60) drives what every user sees; the rules R3 to R5 run on the replayed traffic as the clock goes by (R1 and R2 need a contact time that the dataset does not have). A Live / Replay switch in the interface picks the source of the data. Confirmed by the supervising teacher (reported on 2026-11-20). See [historical data](historical-data.md#replay-mode) |
| D-21 | One theme: dark | Decided on 2026-11-15, narrowing D-19: the light theme (B · Papyrus) and its switch are dropped. The map, the home page and the radar screens are drawn for the dark theme, and keeping two themes meant keeping two of every colour. The home page no longer carries the replay or the choice of the data source either; the replay is driven by a floating player at the bottom of the application pages. See [brand guidelines](brand/brand-guidelines.md#3-the-retained-theme) |
| D-23 | Two live sources | Decided on 2026-11-20, reopening D-05: the adsb.fi open data API is collected **in parallel** with OpenSky, every 5 s over a circle of 250 NM around Paris (the largest the API serves), while OpenSky keeps its profiles. Each user picks what they see with the switch **OpenSky \| adsb.fi \| Rejeu**, adsb.fi by default; each source has its own aircraft, flights, observations and alerts. R3 to R5 compare the latest observation with the one at least 10 s back, R1 and R2 say nothing within 20 km of the edge of the area of the source, the times of adsb.fi are cut to the second, its registration and model fill the aircraft, and its observations are deleted after 7 days (the one physical deletion). Not put to the supervising teacher yet. See [data sources](data-sources.md) |
| D-22 | Signed vertical rate for R3 | Decided on 2026-11-15, refining R3 (D-04): the observed value of R3 is the signed vertical rate, negative in a descent, so an alert says which way the aircraft went. The rule still triggers on the size of the rate. Alerts stored before keep their unsigned value (a descent of 40 m/s was stored as 40). The threshold stays positive and applies both ways. Confirmed by the supervising teacher (reported on 2026-11-20). See [business rules](business-rules.md#rules) |

## Team decisions pending confirmation

Taken on 2026-11-03 to draw the [UML diagrams](uml/use-cases.md). Several go beyond the project sheet or settle points of the specifications. They are the team's choice, not the sheet's, and were confirmed with the supervising teacher on 2026-11-12.

Answers of the supervising teacher, reported on 2026-11-20:

| Topic | Answer |
| --- | --- |
| Automated collection with OpenSky (V-01) | Acceptable without a licence |
| Anonymising aircraft at the defence | Not needed |
| Dashboard open to a User (2026-11-15) | Confirmed |
| Accounts created by a Supervisor (2026-11-14) | Confirmed |
| Signed vertical rate for R3 (D-22) | Confirmed |
| Replay mode (D-20) | Confirmed |
| Specifications | Only the project sheet is binding; the delivery details of the specifications apply |
| AI module (bonus) | Counts in the grading |
| Licence of the repository | None needed |

The deployment and the estimated position of the aircraft between two reports are the team's own choices, not put to the teacher.

| Topic | Decision | Settles |
| --- | --- | --- |
| Supervisor scope | Dashboard, alerts, threshold changes, account management, and every User use case including trajectories | A-02, C-06 |
| Account creation | Self sign-up (role User); the Supervisor modifies roles, deactivates and deletes | C-02, C-05 |
| Processing an alert | `processedAt` and `processedBy` on the alert; no separate state | C-03 |
| Thresholds | Stored in the `Rule` entity, changed by the Supervisor | A-02 |
| R1 and R2 | R1 is the time since the last message received; R2 is the age of the last known position | A-01 |
| Flights | `Flight` is an explicit entity grouping observations. An observation joins the flight of the same `icao24` when at most N minutes separate it from the previous one; otherwise a new flight starts | D-06 |
| Authentication | Built in the API: FastAPI, JWT of about 15 minutes, revocable refresh token in an `HttpOnly` cookie, argon2id. Keycloak dropped | A-06 |
| Processing | Collection and evaluation run as scheduled tasks in the API; no worker container. Evaluation runs right after each collection | D-05 |
| Collection | Live collection with two profiles switched by configuration: Île-de-France every 30 s (1 credit per request) or metropolitan France every 120 s (3 credits). The collection itself never reads historical data; a replay of past traffic is a separate mode, see D-20 (decided on 2026-11-13, which reopened D-05). Since 2026-11-20 adsb.fi is collected in parallel, see D-23 | D-05, D-20, D-23 |
| Mapping and CI | Leaflet (the `react-leaflet` wrapper depends on its licence, see D-01); GitHub Actions, scored in [technology choices](technology-choices.md) | D-01, D-02 |
| Alerts | Aircraft, rule, date and time, message mandatory; observed value, threshold and criticality optional | A-03 |
| Dashboard | Active alerts, tracked aircraft, alert statistics, collection state. Flight statistics: duration and distance, altitude and speed, number of observations | A-04 |
| Scope | Every requirement of the specifications is to be developed, including flight statistics (BF-08), alert configuration (UC-05) and account management (UC-06) | C-01, C-04 |
| Account deletion | A user can request it; the account is anonymised, never deleted, following the database guide | C-05 |
| Dashboard for a User | The dashboard is open to every account in read only: the figures, the active alerts, the chart and the state of the collection (without error text). Alerts, rules and accounts stay the Supervisor's. Added on 2026-11-15, confirmed by the teacher (reported on 2026-11-20) | A-02, A-04 |
| Position of an aircraft between two reports | The map moves each aircraft from its last report at its heading and ground speed, for 90 seconds at most, and draws a line of its next 15 minutes at the same heading and speed. This is an estimate, labelled as such on the card of the followed aircraft; it is not stored and no rule reads it. Added on 2026-11-15; the team's own choice, not put to the teacher | A-04 |
| Accounts created by a Supervisor | Besides self sign-up, a Supervisor creates an account (UC-06); the application generates a provisional password, shown once, that the owner must replace at the first login. A Supervisor cannot change their own role or state, or anonymise themselves, from the list, and the last active Supervisor stays. Added on 2026-11-14, confirmed by the teacher (reported on 2026-11-20) | C-02 |
| AI module | Shown in the diagrams as optional, with an anomaly score | Bonus |

Taken on 2026-11-09 for the collection work package (`feat/collection-dashboard`). Same status as the decisions above: the team's choice, confirmed with the supervising teacher on 2026-11-12.

| Topic | Decision | Settles |
| --- | --- | --- |
| Gap between two flights | N = 30 minutes, read from the setting `COLLECTION_FLIGHT_GAP_MINUTES` | D-06 |
| Altitude | The barometric altitude feeds `NB_ALTITUDE`; the geometric altitude is used only when the barometric one is missing | [OpenSky Network](opensky.md#fields-used-by-the-rules) |
| Aircraft on the ground | Stored like the other aircraft; the rules decide whether to ignore them | |
| Airports and aircraft metadata | The origin and destination airports of flights and the import of the OpenSky aircraft metadata (registration, model, airline) are postponed until after the first collection pull request. Since 2026-11-20, adsb.fi fills the registration and the model of its own aircraft (D-23) | |
| Bounding boxes | Île-de-France: latitude 48.0 to 49.3, longitude 1.4 to 3.6 (2.86 square degrees, 1 credit per request). Metropolitan France: latitude 41.3 to 51.1, longitude −5.2 to 9.6 (145 square degrees, 3 credits) | D-05 |

## Not in the project sheet

Everything below comes from the specifications (`Cahier_Des_Charge_Projet_Fil_Rouge.pdf`). It does not appear in the project sheet, so none of it is binding. The supervising teacher said (reported on 2026-11-20) that only the project sheet is binding, except the [delivery details](../ROADMAP.md#delivery-details-not-in-the-project-sheet), which follow the specifications. The contradictions below are kept for the record and do not bind the team.

### Contradictions in the specifications

| ID | Topic | What the specifications say | Question |
| --- | --- | --- | --- |
| C-01 | Priority of BF-08 | CA-01 refers to "priority E functional requirements (BF-01 to BF-12)", but §III.1 gives BF-08 (flight statistics) priority I | Is BF-08 required for acceptance? |
| C-02 | Account creation | BF-01 includes account creation; UC-06 has the Supervisor create accounts; BF-14 (account administration by the Supervisor) is priority I | Can users sign up themselves, or does a Supervisor create every account? |
| C-03 | Processing alerts | UC-04 lets the Supervisor mark an alert as processed and updates its state, but BF-12 and the Alert entity (§VI.1.9) have no such state | Does an alert store a processing state? |
| C-04 | Acceptance scope | Priority E is defined as "required for acceptance", yet acceptance testing (§IX.2) covers UC-01 to UC-06, which include UC-05 (BF-13, priority I, "eventually") and UC-06 (BF-14, priority I) | Are UC-05 and UC-06 required for acceptance? |
| C-05 | Account deletion | §VII.3 requires the ability to delete an account under the GDPR; UC-06 only lists create, modify and deactivate, and no requirement covers deletion | How and by whom is an account deleted? |
| C-06 | Supervisor access to trajectories | UC-01 explicitly extends to the Supervisor; UC-02 names only the User as actor | Can the Supervisor view trajectories? |

### Milestones

| ID | Topic | Detail |
| --- | --- | --- |
| G-01 | Requirements with no milestone | The wording of J2 and J3 does not name BF-07, BF-08, BF-13 or BF-14 |
| D-07 | Milestone dates | Unknown; every due date is "to be defined" |
| D-08 | Status of J1 | Cannot be checked: the project sheet defines no milestone |

### Checks to do

| ID | Topic | Detail |
| --- | --- | --- |
| V-01 | OpenSky Network conditions | Quotas and authentication checked on 2026-11-03 (see [architecture](architecture.md#data-source)); terms of use read on 2026-11-06 (see [OpenSky Network](opensky.md)). Settled: the supervising teacher said (reported on 2026-11-20) that the automated collection through the REST API is acceptable without a licence from OpenSky (§V.1, §VII.1, §VII.3). The terms still forbid redistributing the data |
| V-02 | Public sharing | Settled on 2026-11-09: the supervising teacher agreed to make the repository public (§V.2) |
| V-03 | Teacher access | Settled on 2026-11-09: the repository is public, so the supervising teacher can read it (§VIII.2) |
| V-04 | adsb.fi terms of use | Read on 2026-11-20 (see [data sources](data-sources.md#terms-of-use-of-adsbfi)): the open data is for personal, non-commercial use, adsb.fi must be cited with a link to its home page, and refused requests count against the limit of one request per second. Assumption of the team: a non-commercial course project fits "personal". The footer cites adsb.fi with a link. To confirm with the supervising teacher, as V-01 was for OpenSky |
