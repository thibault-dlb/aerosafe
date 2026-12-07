# Data model

Source: project sheet §4 to §6; specifications §VI.1.2, §VI.1.4, §VI.1.9 and §V.2 for the entity list; team decisions of 2026-11-03 (A-06, C-03, D-04, D-05, D-06, D-15, D-17, D-18); [decisions of 2026-11-06](#decisions-of-2026-11-06); collection decisions of 2026-11-09 in [open points](open-points.md#team-decisions-pending-confirmation).

This is the logical schema derived from the [class diagram](uml/class-diagram.md). It follows the [database conventions](database-conventions.md). The SQL is the Alembic migrations in `src/api/database/migrations/`.

**Status: draft for team review.** The schema is implemented by the SQLAlchemy models in `src/api/models/` and the Alembic migrations in `src/api/database/migrations/` (one table or reference list per migration, each with its `down`). These are the source of truth: the first design, a `db/schema.sql` that was never applied as it was written, has been removed so that two descriptions of the schema cannot disagree. Once a migration is merged it is never changed: a correction is a new migration (conventions §9).

## Tables

| Class | Table | Type | Summary |
|---|---|---|---|
| Aircraft | `AERONEF` | Business | ICAO24 address (business key, unique for each source), public ULID, registration, model, airline, source of the data (live or replay, D-20) |
| Flight | `VOL` | Business | Observations of one aircraft with at most N minutes between them (D-06), public ULID, origin and destination airports |
| Observation | `OBSERVATION` | Business | One OpenSky state vector: last contact, position time, PostGIS position, altitude, speed, heading, on ground |
| Rule | `REGLE` | Business | Code, description, threshold, unit, default criticality; thresholds editable by the Supervisor (UC-05) |
| Alert | `ALERTE` | Business | Public ULID, aircraft, rule, trigger time, end of episode, observed value, threshold copied at trigger time, message, criticality, processing, and the verdict of the AI module on its data |
| DetectionModel | `MODELE_DETECTION` | Business | One row per anomaly model that scored traffic: public ULID, version, algorithm, period and number of the training windows, SHA-256 of its file |
| AnomalyScore | `SCORE_ANOMALIE` | Business | Score from 0 to 100 of the last minutes of a flight: aircraft, flight, model, factor, instant, score and raw error |
| User | `UTILISATEUR` | Business | Public ULID, email, argon2id password hash, role, provisional-password flag; anonymised, never deleted (A-06, D-17) |
| RefreshToken | `JETON_RAFRAICHISSEMENT` | Business | Hash of a refresh token, expiry, revocation |
| CollectionRun | `EXECUTION_COLLECTE` | Business | One collection cycle of a live source (OpenSky or adsb.fi): source, start (also the `now` given to the rules engine), end, status, profile, state vectors received, stored and rejected, credits left (OpenSky), collection error, evaluation error |
| CollectionParameter | `PARAMETRE_COLLECTE` | Business | One row per live source: whether the Supervisor paused its collection, when, and who (D-23) |
| ReplayParameter | `PARAMETRE_REJEU` | Business | Single row: the replay clock shared by every user (simulated instant at the last change, real instant of that change, speed, pause, last instant evaluated by the rules engine, who) (D-20) |
| Role | `R_ROLE` | Reference | `USER`, `SUPERVISOR` |
| Criticality | `R_CRITICITE` | Reference | `LOW`, `MEDIUM`, `HIGH` |
| Unit | `R_UNITE` | Reference | `s`, `m/s`, `m/s²`, `°/s`, `score` |
| AnomalyFactor | `R_FACTEUR_ANOMALIE` | Reference | `VERTICAL`, `SPEED`, `HEADING`, `PROFILE`: what explains a score most |
| MeasurementVerdict | `R_VERDICT_MESURE` | Reference | `ERROR`, `REAL`, `UNSURE`: whether the data behind an alert can be trusted |
| Model | `R_MODELE` | Reference | Aircraft models, from the OpenSky aircraft metadata and from adsb.fi, which sends the type code and its description |
| Airline | `R_COMPAGNIE` | Reference | Airlines, from the OpenSky aircraft metadata |
| Airport | `R_AEROPORT` | Reference | Origin and destination airports of flights |
| CollectionStatus | `R_STATUT_COLLECTE` | Reference | `SUCCESS`, `PARTIAL`, `FAILED`, `RATE_LIMITED`, `SKIPPED` |
| CollectionProfile | `R_PROFIL_COLLECTE` | Reference | `ILE_DE_FRANCE`, `FRANCE` (OpenSky), `ADSBFI_250NM` (adsb.fi) |
| DataSource | `R_SOURCE_DONNEE` | Reference | `DIRECT` (live collection of OpenSky, key 1), `REJEU` (replayed historical traffic) (D-20), `ADSBFI` (live collection of adsb.fi) (D-23) |
| None | `audit_actions` | Technical | `create`, `update`, `delete` |
| None | `audit_logs` | Technical | Append-only log of threshold changes and anonymisations |

The last two business tables and the two references of the AI module are described in [AI module](ai-module.md).

## Entity-relationship diagram

Technical columns (`created_at`, `updated_at`, `deleted_at`) are on every business table and omitted below. So are the `audit_actions` and `audit_logs` tables.

```mermaid
erDiagram
    AERONEF ||--o{ OBSERVATION : "emits"
    AERONEF ||--o{ VOL : "performs"
    VOL |o--o{ OBSERVATION : "groups"
    AERONEF ||--o{ ALERTE : "concerned by"
    REGLE ||--o{ ALERTE : "triggers"
    R_UNITE ||--o{ REGLE : "measures"
    R_CRITICITE |o--o{ REGLE : "default for"
    R_CRITICITE |o--o{ ALERTE : "rates"
    UTILISATEUR |o--o{ ALERTE : "processes"
    R_ROLE ||--o{ UTILISATEUR : "has"
    UTILISATEUR ||--o{ JETON_RAFRAICHISSEMENT : "owns"
    R_MODELE |o--o{ AERONEF : "types"
    R_COMPAGNIE |o--o{ AERONEF : "operates"
    R_AEROPORT |o--o{ VOL : "origin of"
    R_AEROPORT |o--o{ VOL : "destination of"
    R_STATUT_COLLECTE ||--o{ EXECUTION_COLLECTE : "ends with"
    R_PROFIL_COLLECTE ||--o{ EXECUTION_COLLECTE : "configures"
    UTILISATEUR |o--o| PARAMETRE_COLLECTE : "pauses or resumes"
    UTILISATEUR |o--o| PARAMETRE_REJEU : "drives"
    R_SOURCE_DONNEE ||--o{ AERONEF : "comes from"
    R_SOURCE_DONNEE ||--o{ EXECUTION_COLLECTE : "collected by"
    R_SOURCE_DONNEE ||--|| PARAMETRE_COLLECTE : "paused by"
    AERONEF ||--o{ SCORE_ANOMALIE : "scored"
    VOL ||--o{ SCORE_ANOMALIE : "scored"
    MODELE_DETECTION ||--o{ SCORE_ANOMALIE : "gives"
    R_FACTEUR_ANOMALIE ||--o{ SCORE_ANOMALIE : "explains"
    R_VERDICT_MESURE |o--o{ ALERTE : "judges the data of"

    AERONEF {
        bigint ID PK
        text CD_ULID UK
        text CD_ICAO24 UK
        text LB_IMMATRICULATION
        bigint ID_MODELE FK
        bigint ID_COMPAGNIE FK
        bigint ID_SOURCE_DONNEE FK
    }
    VOL {
        bigint ID PK
        text CD_ULID UK
        bigint ID_AERONEF FK
        text LB_INDICATIF
        timestamptz DT_DEBUT
        timestamptz DT_FIN
        bigint ID_AEROPORT_ORIGINE FK
        bigint ID_AEROPORT_DESTINATION FK
    }
    OBSERVATION {
        bigint ID PK
        bigint ID_AERONEF FK
        bigint ID_VOL FK
        timestamptz DT_DERNIER_CONTACT
        timestamptz DT_POSITION
        geometry GEO_POSITION
        numeric NB_ALTITUDE
        numeric NB_VITESSE
        numeric NB_CAP
        boolean BL_AU_SOL
    }
    REGLE {
        bigint ID PK
        text CD_REGLE UK
        text LB_DESCRIPTION
        numeric NB_SEUIL
        bigint ID_UNITE FK
        bigint ID_CRITICITE FK
        boolean is_active
    }
    ALERTE {
        bigint ID PK
        text CD_ULID UK
        bigint ID_AERONEF FK
        bigint ID_REGLE FK
        timestamptz DT_DECLENCHEMENT
        timestamptz DT_FIN_EPISODE
        numeric NB_VALEUR_OBSERVEE
        numeric NB_SEUIL
        text LB_MESSAGE
        bigint ID_CRITICITE FK
        timestamptz DT_TRAITEMENT
        bigint ID_UTILISATEUR FK
        bigint ID_VERDICT_MESURE FK
        numeric NB_PROBABILITE_ERREUR
        timestamptz DT_VERDICT
    }
    MODELE_DETECTION {
        bigint ID PK
        text CD_ULID UK
        text CD_VERSION UK
        text LB_ALGORITHME
        timestamptz DT_DEBUT_DONNEES
        timestamptz DT_FIN_DONNEES
        bigint NB_FENETRES
        text LB_EMPREINTE
    }
    SCORE_ANOMALIE {
        bigint ID PK
        bigint ID_AERONEF FK
        bigint ID_VOL FK
        bigint ID_MODELE_DETECTION FK
        bigint ID_FACTEUR_ANOMALIE FK
        timestamptz DT_CALCUL
        numeric NB_SCORE
        numeric NB_ERREUR
    }
    UTILISATEUR {
        bigint ID PK
        text CD_ULID UK
        text LN_EMAIL UK
        text LB_HASH_MOT_DE_PASSE
        bigint ID_ROLE FK
        timestamptz DT_ANONYMISATION
        boolean BL_MOT_DE_PASSE_PROVISOIRE
        timestamptz DT_REVOCATION_SESSIONS
        boolean is_active
    }
    JETON_RAFRAICHISSEMENT {
        bigint ID PK
        bigint ID_UTILISATEUR FK
        text CD_HASH_JETON UK
        timestamptz DT_EXPIRATION
        timestamptz DT_REVOCATION
    }
    R_ROLE {
        bigint ID PK
        text CD_ROLE UK
        text LB_ROLE
        boolean is_active
    }
    R_CRITICITE {
        bigint ID PK
        text CD_CRITICITE UK
        text LB_CRITICITE
        boolean is_active
    }
    R_UNITE {
        bigint ID PK
        text CD_UNITE UK
        text LB_UNITE
        boolean is_active
    }
    R_MODELE {
        bigint ID PK
        text CD_MODELE UK
        text LB_MODELE
        boolean is_active
    }
    R_COMPAGNIE {
        bigint ID PK
        text CD_COMPAGNIE UK
        text LB_COMPAGNIE
        boolean is_active
    }
    R_AEROPORT {
        bigint ID PK
        text CD_AEROPORT UK
        text LB_AEROPORT
        boolean is_active
    }
    EXECUTION_COLLECTE {
        bigint ID PK
        timestamptz DT_DEBUT
        timestamptz DT_FIN
        bigint ID_STATUT_COLLECTE FK
        bigint ID_PROFIL_COLLECTE FK
        bigint ID_SOURCE_DONNEE FK
        integer NB_ETATS_RECUS
        integer NB_ETATS_STOCKES
        integer NB_ETATS_REJETES
        integer NB_CREDITS_RESTANTS
        text LB_ERREUR
        text LB_ERREUR_EVALUATION
    }
    PARAMETRE_COLLECTE {
        bigint ID PK
        bigint ID_SOURCE_DONNEE FK, UK
        boolean BL_EN_PAUSE
        timestamptz DT_CHANGEMENT
        bigint ID_UTILISATEUR FK
    }
    R_STATUT_COLLECTE {
        bigint ID PK
        text CD_STATUT_COLLECTE UK
        text LB_STATUT_COLLECTE
        boolean is_active
    }
    R_PROFIL_COLLECTE {
        bigint ID PK
        text CD_PROFIL_COLLECTE UK
        text LB_PROFIL_COLLECTE
        boolean is_active
    }
    PARAMETRE_REJEU {
        bigint ID PK
        timestamptz DT_INSTANT_SIMULE
        timestamptz DT_CHANGEMENT
        integer NB_VITESSE
        boolean BL_EN_PAUSE
        timestamptz DT_DERNIERE_EVALUATION
        bigint ID_UTILISATEUR FK
    }
    R_SOURCE_DONNEE {
        bigint ID PK
        text CD_SOURCE_DONNEE UK
        text LB_SOURCE_DONNEE
        boolean is_active
    }
```

## Cardinalities

- An aircraft emits zero or more observations and performs zero or more flights; each belongs to exactly one aircraft.
- A flight groups one or more observations; an observation belongs to zero or one flight. Observations without a flight are not used by R3 to R5.
- An aircraft is concerned by zero or more alerts; a rule triggers zero or more alerts; an alert has exactly one aircraft and one rule.
- A rule has exactly one unit and zero or one default criticality. An alert has zero or one criticality.
- An alert is processed by zero or one user. A user has exactly one role and owns zero or more refresh tokens.
- An aircraft has zero or one model and zero or one airline. A flight has zero or one origin airport and zero or one destination airport.
- A collection cycle has exactly one status, one profile and one source. Each row of `PARAMETRE_COLLECTE` belongs to one live source and records zero or one Supervisor, the last one who paused or resumed its collection.
- An aircraft has exactly one source of data. The single row of `PARAMETRE_REJEU` records zero or one Supervisor, the last one who started, paused or sped up the replay.

## Table lifecycle

Nothing is deleted physically while the project runs, with one exception decided on 2026-11-20 (D-23): the observations of adsb.fi older than 7 days, deleted every hour, since they weigh about 3.8 GB a day and a soft delete would keep their disk. Their anomaly scores go with them. At the end of the project, the collected data is removed with the database, as the OpenSky terms require.

| Table | Created by | Modified by | Deleted by | Expected volume |
|---|---|---|---|---|
| `AERONEF` | Collector, at the first observation of an ICAO24 address in its source (`DIRECT` for OpenSky, `ADSBFI` for adsb.fi); the historical import, for each flight of the dataset (source `REJEU`, D-20) | The adsb.fi collector, for the registration and the model it sends (a missing value never erases a known one); later the import of the OpenSky aircraft metadata | Nobody | One row per aircraft seen; for the replay of the year 2022 over France and 100 km, about 318 000 rows, one for each flight |
| `VOL` | Collector, when a new flight starts (D-06) | Collector, which closes the flight | The adsb.fi purge, through `deleted_at`, for the flights ended before its cutoff, whose observations are all deleted | One row per flight |
| `OBSERVATION` | Collector, at each collection | Collector | The adsb.fi purge, **physically**, for the adsb.fi observations older than `ADSBFI_RETENTION_DAYS` (7); the other ones are kept for the project | One row per aircraft and collection: 2 880 collections a day for Île-de-France every 30 s, 720 for metropolitan France every 120 s (D-05), 17 280 for adsb.fi every 5 s. About 130 000 rows a day for OpenSky over Île-de-France, about 12 million for adsb.fi over 250 NM (3.8 GB a day, about 27 GB for the week kept) |
| `REGLE` | Initial data, then an `INSERT` for each new rule (NF-06) | Supervisor, for the threshold (UC-05) | Supervisor, through `deleted_at` | 6 rows: R1 to R5 and `IA` |
| `ALERTE` | Rules engine | Rules engine, for the end of episode; Supervisor, who marks it as processed (C-03) | Supervisor, through `deleted_at` | To measure during the first real collection, since it depends on the thresholds (D-04) |
| `MODELE_DETECTION` | AI module, the first time a model scores traffic | Nobody | Nobody | One row per trained model |
| `SCORE_ANOMALIE` | AI module, at most every 30 s for each flight | Nobody, except the removal of a restarted replay | A restart of the replay and the adsb.fi purge (7 days), through `deleted_at` for the replay and physically for adsb.fi | About 2 million rows a day for adsb.fi, about 80 000 for one simulated day of replay |
| `UTILISATEUR` | The API, at registration | The API, including anonymisation on request (A-06) | Never: the row is anonymised | A few dozen accounts (estimate) |
| `JETON_RAFRAICHISSEMENT` | The API, at login and at each refresh (rotation) | The API, which revokes it | Automatic task, through `deleted_at`, once the token has expired | One row per login and per refresh, so about one every 15 minutes of activity per user |
| `audit_logs` | The API, in the transaction of the audited change | Nobody: a trigger rejects any change | Nobody | One row per threshold change or anonymisation |
| `EXECUTION_COLLECTE` | Collector, at the start of each cycle of its source, also when its collection is paused (status `SKIPPED`) | Collector, during its own cycle only: counts, credits left, status, errors, then `DT_FIN`, written last, after the rules evaluation. Once `DT_FIN` is set, nobody modifies the row | Nobody | One row per cycle: 2 880 a day for Île-de-France every 30 s, 720 for metropolitan France every 120 s, 17 280 for adsb.fi |
| `PARAMETRE_COLLECTE` | Migrations, which insert one row per live source (not paused) | Supervisor, through the API, to pause or resume the collection of a source; the collector only reads it | Nobody | One row per live source, enforced by a unique index on `ID_SOURCE_DONNEE` |
| `PARAMETRE_REJEU` | A migration, which inserts the single row (paused, never started) | Supervisor, through the API, to start, pause, resume or speed up the replay; the replay scheduler writes the last instant evaluated | Nobody | Exactly one row, enforced by a unique index on a constant |
| `R_SOURCE_DONNEE` | Migrations, which insert `DIRECT` first (key 1), `REJEU`, then `ADSBFI`. `AERONEF`, `EXECUTION_COLLECTE` and `PARAMETRE_COLLECTE` have no default source (migrations `0064` to `0066`): a writer always gives it | Nobody | Nobody (`is_active`) | 3 rows |

## Deviation from the guide

The [conventions](database-conventions.md#15-traces-geometry-and-drawings-p-17-and-18) ask for one row per trace, never a table of points. `OBSERVATION` keeps one point per row on purpose (decided on 2026-11-06):

- each point is a measurement with its own times, altitude, speed, heading and on-ground status, which a `LINESTRING` cannot hold;
- R1 and R2 read the latest observation, and R3 to R5 compare two consecutive observations;
- observations arrive one at a time, so a trace would be rewritten at each collection.

The trajectory of a flight is read through the (`ID_VOL`, `DT_POSITION`) index, so no trace is stored on `VOL`.

## Integrity constraints

| Table | Constraint |
|---|---|
| All | `ID` is `BIGINT GENERATED ALWAYS AS IDENTITY` |
| All | Every foreign key is `ON DELETE RESTRICT`. Nothing is deleted physically, the old adsb.fi observations aside: business tables use `deleted_at`, reference tables `is_active`, users are anonymised |
| `AERONEF`, `VOL`, `ALERTE`, `UTILISATEUR` | `CD_ULID` is unique and has 26 Crockford base 32 characters; the application generates it |
| `AERONEF` | `CD_ICAO24` has 6 lowercase hexadecimal characters and is unique for each source: the pair (`CD_ICAO24`, `ID_SOURCE_DONNEE`) is unique, since the synthetic code of a replayed flight can equal the address of a real aircraft (D-20) |
| `VOL` | `DT_FIN` is on or after `DT_DEBUT` when known, since a flight can hold a single observation |
| `OBSERVATION` | Unique pair (`ID_AERONEF`, `DT_DERNIER_CONTACT`), so the same state vector is never stored twice |
| `OBSERVATION` | Foreign key (`ID_VOL`, `ID_AERONEF`) to `VOL` (`ID`, `ID_AERONEF`), so a flight always belongs to the aircraft of its observations |
| `OBSERVATION` | `DT_POSITION` ≤ `DT_DERNIER_CONTACT`; `NB_VITESSE` ≥ 0; `NB_CAP` from 0 to under 360 |
| `REGLE` | `CD_REGLE` is unique and free text, so R6 can be added with an `INSERT` (NF-06); `NB_SEUIL` ≥ 0 |
| `ALERTE` | `DT_TRAITEMENT` and `ID_UTILISATEUR` are both set or both empty (C-03) |
| `ALERTE` | `DT_FIN_EPISODE` is on or after `DT_DECLENCHEMENT`; an aircraft has at most one open alert per rule, so a situation that lasts raises a single alert, also after a restart of the engine |
| `ALERTE` | `ID_VERDICT_MESURE`, `NB_PROBABILITE_ERREUR` (0 to 1) and `DT_VERDICT` are all set or all empty |
| `SCORE_ANOMALIE` | `NB_SCORE` from 0 to 100; foreign key (`ID_VOL`, `ID_AERONEF`) to `VOL`; one score per aircraft and instant among the rows not deleted. No foreign key to `OBSERVATION`, which the adsb.fi purge empties |
| `MODELE_DETECTION` | `CD_VERSION` is unique; `NB_FENETRES` above 0 |
| `audit_logs` | Append-only: triggers reject `UPDATE`, `DELETE` and `TRUNCATE`, and the application user only has `SELECT` and `INSERT` |
| `UTILISATEUR` | `LN_EMAIL` is unique; the password hash may only be empty once the account is anonymised |
| `JETON_RAFRAICHISSEMENT` | `CD_HASH_JETON` is unique; only the hash is stored |
| `EXECUTION_COLLECTE` | `DT_FIN` is on or after `DT_DEBUT` when known; `NB_ETATS_RECUS`, `NB_ETATS_STOCKES` and `NB_ETATS_REJETES` default to 0 and are never negative |
| `PARAMETRE_COLLECTE` | One row per live source: the unique index `uq_parametre_collecte_source_donnee` on `ID_SOURCE_DONNEE` rejects a second row for a source (it replaced, in migration 0059, the unique index on a constant of the single row) |
| `PARAMETRE_REJEU` | A single row: the unique index `uq_parametre_rejeu_ligne_unique` on the constant `true`; `NB_VITESSE` is above 0 |

`updated_at` is kept current by a `BEFORE UPDATE` trigger on every business table.

## Indexes

Every foreign key is indexed, except `OBSERVATION.ID_AERONEF`, which is the first column of the unique pair.

| Index | Why |
|---|---|
| `OBSERVATION` (`ID_AERONEF`, `DT_DERNIER_CONTACT`), unique | History of one aircraft and its latest observation (R1, R2) |
| `OBSERVATION` (`ID_VOL`, `DT_POSITION`) | Trajectory of a flight (BF-05, BF-07), consecutive points for R3 to R5 |
| `OBSERVATION` (`DT_DERNIER_CONTACT`) | The engine reads the latest observations after each collection (BF-09) |
| `OBSERVATION` GiST (`GEO_POSITION`) | Search by area (UC-01, D-18) |
| `OBSERVATION` (`ID_VOL`, `DT_DERNIER_CONTACT`) | Latest contact of each open flight, read at each collection to group the observations and close the stale flights (D-06) |
| `VOL` (`ID_AERONEF`, `DT_DEBUT`) | Flights of one aircraft |
| `VOL` (`ID_AERONEF`), on open flights only (`DT_FIN IS NULL`) | Open flights of the aircraft received, read at each collection |
| `VOL` (`ID`, `ID_AERONEF`), unique | Target of the composite foreign key from `OBSERVATION` |
| `AERONEF` GIN (`LB_IMMATRICULATION`), `R_COMPAGNIE` GIN (`LB_COMPAGNIE`), with `pg_trgm` | "Contains" search on aircraft (BF-04) |
| `ALERTE` (`ID_AERONEF`, `ID_REGLE`), unique, on open alerts only | One open episode per aircraft and rule |
| `SCORE_ANOMALIE` (`ID_VOL`, `DT_CALCUL`) | Score curve of a flight |
| `SCORE_ANOMALIE` (`DT_CALCUL`), and one per foreign key | Comparison over a period (UC-07) and purge |
| `audit_logs` (`table_name`, `record_id`), and one per foreign key | History of one row |
| `ALERTE` (`DT_DECLENCHEMENT`), and one per foreign key | Filter and sort alerts on the dashboard (BF-12) |
| `EXECUTION_COLLECTE` (`DT_DEBUT`) | Latest cycle on the dashboard and history newest first, paged by `DT_DEBUT` (keyset); PostgreSQL reads the B-tree backwards for `ORDER BY "DT_DEBUT" DESC` |
| `EXECUTION_COLLECTE` (`ID_STATUT_COLLECTE`, `DT_DEBUT`) | Latest successful cycle, without reading back through the skipped ones; also indexes the foreign key to `R_STATUT_COLLECTE` |
| `EXECUTION_COLLECTE` (`ID_SOURCE_DONNEE`, `DT_DEBUT`) | Latest cycles of one source; also indexes the foreign key to `R_SOURCE_DONNEE` |
| One per foreign key on `AERONEF`, `VOL`, `REGLE`, `UTILISATEUR`, `JETON_RAFRAICHISSEMENT`, `EXECUTION_COLLECTE`, `PARAMETRE_COLLECTE`, `PARAMETRE_REJEU` | Conventions: foreign keys are never indexed automatically |

No migration of the replay touches `OBSERVATION` and none adds an index to it: on the whole year of 2022 over France and 100 km (856 million rows, about 272 GB), a rewrite would take hours and each index about 30 minutes and 27 GB or more. The replay reads it through the indexes above only: a range of (`DT_DERNIER_CONTACT`) for the aircraft present at an instant, and (`ID_AERONEF`, `DT_DERNIER_CONTACT`) for one aircraft.

## Initial data

| Rule | Description | Threshold | Unit | Criticality |
|---|---|---|---|---|
| R1 | Too long a delay since the last contact | 300 | s | Medium |
| R2 | A position that has become too old | 600 | s | Low |
| R3 | A large change in altitude | 30 | m/s | High |
| R4 | A large change in speed | 2 | m/s² | Medium |
| R5 | A large change in heading | 5 | °/s | Medium |
| IA | An unusual flight behaviour according to the model | 99.9 | score | Medium |

These thresholds are a proposal (D-04). The calculation window (10 s ≤ Δt ≤ 300 s) and the minimum speed of 50 m/s for R5 are fixed parameters of the rule code, not stored. See [business rules](business-rules.md).

Collection reference rows:

| Table | Code | Label |
|---|---|---|
| `R_STATUT_COLLECTE` | `SUCCESS` | Succès |
| `R_STATUT_COLLECTE` | `PARTIAL` | Partiel |
| `R_STATUT_COLLECTE` | `FAILED` | Échec |
| `R_STATUT_COLLECTE` | `RATE_LIMITED` | Quota OpenSky atteint |
| `R_STATUT_COLLECTE` | `SKIPPED` | Ignorée, collecte en pause |
| `R_PROFIL_COLLECTE` | `ILE_DE_FRANCE` | Île-de-France, toutes les 30 s |
| `R_PROFIL_COLLECTE` | `FRANCE` | France métropolitaine, toutes les 120 s |
| `R_PROFIL_COLLECTE` | `ADSBFI_250NM` | adsb.fi, 250 NM autour de Paris, toutes les 5 s |
| `R_SOURCE_DONNEE` | `ADSBFI` | Collecte adsb.fi en direct |

The period and the area of each profile are settings of the collector, not columns: the table only lets each cycle record which profile it used. `PARAMETRE_COLLECTE` starts with one row per live source, not paused.

## Data rules

- Source: data comes from the OpenSky Network. The collector cleans and validates it (§VII.1), then stores it.
- History: stored history allows trajectory reconstruction and analysis even when OpenSky is unavailable (NF-04).
- Units: altitude in metres, speed in metres per second, heading in degrees, as provided by OpenSky. Positions in WGS 84 (SRID 4326).
- Positions: the collector rounds coordinates to 6 decimals, about 11 cm.
- Altitude: `NB_ALTITUDE` holds the barometric altitude, or the geometric altitude when the barometric one is missing (decided on 2026-11-09).
- Aircraft on the ground are stored like the others; the rules decide whether to ignore them (decided on 2026-11-09).
- Aircraft details: the registration, model and airline come from the OpenSky aircraft metadata, joined on the ICAO24 address. Its terms of use are to be checked before the import. The import, like the origin and destination airports of flights, is postponed until after the first collection pull request (decided on 2026-11-09).
- Reading data: a base repository class on SQLAlchemy excludes soft-deleted rows from every read. Reading a deleted row must be requested explicitly.
- Public identifiers: the API exposes `CD_ULID`, never `ID`. The `BIGINT` key stays internal and is used for joins.
- Heading: `NB_CAP` keeps 2 decimals and stays under 360. The collector rounds the heading to 2 decimals, then turns 360 into 0, since both are the same heading. Otherwise a value such as 359.996 is rounded to 360.00 by the column and the whole observation is rejected.
- Flights: an observation joins the current flight of its aircraft when at most N minutes separate it from the previous one; otherwise a new flight starts (D-06). N is a setting of the collector, `COLLECTION_FLIGHT_GAP_MINUTES`, set to 30 minutes (decided on 2026-11-09).

## Personal data

Personal data is limited to `UTILISATEUR`: email address and password hash. A deletion request anonymises the row (email replaced by `anonyme-<CD_ULID>@aerosafe.invalid`, hash removed, `DT_ANONYMISATION` set, refresh tokens revoked) so that alerts processed by this user stay consistent. See [project terms](project-terms.md).

A Supervisor who creates an account gives it a generated password: `BL_MOT_DE_PASSE_PROVISOIRE` stays true until its owner chooses their own (migration `0047`, 2026-11-14), and the API refuses everything else meanwhile. Anonymisation sets it back to false.

`DT_REVOCATION_SESSIONS` (migration `0062`) is the instant the sessions of an account were last ended: a password change, a deactivation or an anonymisation. The refresh tokens are revoked, and the API refuses an access token issued before that instant, compared by the second so that the token of the session opened right after the change stays valid. NULL means no session was ever ended. Without it a signed access token kept working for its 15 minutes after the owner changed the password.

The email address is not encrypted: this is an educational project with few accounts, and the password is already hashed.

## Decisions of 2026-11-06

| Point | Decision |
|---|---|
| Retention of observations | Every observation is kept for the project, to feed the optional AI module. Changed on 2026-11-20 (D-23) for adsb.fi only: its observations are kept 7 days, enough to tune the AI module, which is trained on the replayed history |
| Size of `OBSERVATION` | No partitioning; the size of the table is monitored during collection |
| Deletion | Only the Supervisor deletes rules and alerts, and an automatic task deletes expired refresh tokens, always through `deleted_at` |
| Reference data | Airports, airlines and models move to `R_AEROPORT`, `R_COMPAGNIE` and `R_MODELE` |
| Search | "Contains" search with `pg_trgm` |
| Audit | `audit_logs` records threshold changes and anonymisations. Processing an alert is already traced on `ALERTE` |
| Public identifiers | ULID on `AERONEF`, `VOL`, `ALERTE` and `UTILISATEUR` |
| Duplicate alerts | `DT_FIN_EPISODE` on `ALERTE` |

## Points to settle

| Point | Proposal |
|---|---|
| `on_ground` | The team rules use it but the class diagram does not list it. Added here as `BL_AU_SOL`; the class diagram should be updated |
| Default criticality per rule | The class diagram links criticality to the alert only. `REGLE.ID_CRITICITE` is added so the engine knows which criticality to copy |
| Uppercase names | PostgreSQL folds unquoted names to lowercase, so an unquoted `CREATE TABLE R_ROLE` would create `r_role`, not `R_ROLE`. The conventions require uppercase, so the migrations and the models quote every uppercase name. Raw SQL must quote them too: `SELECT "CD_ROLE" FROM "R_ROLE"`. Technical names stay lowercase and unquoted |
