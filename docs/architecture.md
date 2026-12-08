# Architecture

Source: project sheet §8 (authentication, web interface, FastAPI API, PostgreSQL database, rules engine, optional AI module) and step 2 (UML, architecture, database design, module organisation); specifications §VI.1.10 and §VII.1; and [technology choices](technology-choices.md).

This page is the architecture document: components, repository layout, flows and design constraints. The UML diagrams, including the component diagram of the flows between components, are in [uml](uml/component-diagram.md); the deployment and the monitoring are in [installation](installation.md#deploying-on-a-server).

## Components

| Component | Role | Technology |
| --- | --- | --- |
| Authentication | Accounts and roles (User / Supervisor), part of the API | FastAPI, JWT, argon2id |
| Gateway | Single entry point: serves the web interface and routes `/api` to the API | Nginx |
| Web interface | Lookup, analysis and supervision | React, TypeScript, Leaflet used directly (D-01) |
| API | Exposes business services and data | Python, FastAPI |
| Database | Stores aircraft, observations, flights and alerts; positions are PostGIS points | PostgreSQL, PostGIS |
| Collection | Reads each live source on a schedule, cleans it, stores it and closes the finished flights; one scheduler job per source, off by default | Python, APScheduler |
| Live preview | Reads a live source on demand when its collection is off, stores nothing and shares one answer between all the callers | Python, FastAPI |
| Traffic store of the browser | Keeps, for two hours, the reports of the sources that are not collected, so the aircraft pages and the altitude profile work without a history in the database | IndexedDB, with the memory of the page as a fallback |
| Business rules engine | Evaluates rules R1 to R5 and generates alerts | Python |
| [AI module](ai-module.md) (optional) | Scores how unusual each flight is, says whether the data behind an alert look like a measurement error, and compares with the rules; runs inside the evaluation of the rules | NumPy in the API; PyTorch and scikit-learn to train, outside it |

## Repository layout

Decided on 2026-11-03 (D-10), following the Marine Nationale standard.

```text
.
├── docker-compose.yaml        Starts the whole application
├── .env.example               Template of the environment file (.env is never committed)
├── docs/                      Documentation
├── scripts/                   Import of the historical dataset and the base map (PowerShell, Python)
├── run_tests.ps1, run_tests.sh  Python test runner
└── src/
    ├── api/                   Backend (Python, FastAPI)
    │   ├── main.py            Application factory and entry point
    │   ├── config/            Settings, one class per group, read from the environment
    │   ├── core/              Cross-cutting building blocks (database, logger, base model)
    │   ├── middlewares/       HTTP middlewares
    │   ├── models/            SQLAlchemy models
    │   ├── schemas/           Pydantic schemas of the API
    │   ├── routes/            Routers; `v1/` holds the versioned endpoints
    │   ├── services/          Business logic, one package per domain (aircraft, alerts, auth, collection,
    │   │                      dashboard, flights, historical, preview, replay, rules, users)
    │   ├── database/          Alembic migrations
    │   ├── docker/            Container support files (database initialisation)
    │   └── tests/             pytest tests (`unit/`, `api/`, `integration/`)
    ├── front/                 Web interface (React, TypeScript, Vite)
    │   ├── src/
    │   │   ├── components/    Reusable components
    │   │   ├── config/        Runtime configuration
    │   │   ├── hooks/         React hooks
    │   │   ├── i18n/          French and English texts
    │   │   ├── models/        Classes modelling the data
    │   │   ├── pages/         One folder or file per page
    │   │   ├── providers/     React context providers
    │   │   ├── services/      API client, the traffic recorder and its stores, and other services
    │   │   └── test/          Test setup
    │   └── e2e/               Playwright end-to-end tests
    └── nginx/                 Gateway configuration
```

Unit tests of the frontend sit next to the code they test (`*.test.ts`, `*.test.tsx`).

## Stated flows

- Live data is retrieved from two sources in parallel, normalised and stored in PostgreSQL: the OpenSky Network, with two collection profiles switched by configuration (Île-de-France every 30 s, metropolitan France every 120 s), and the adsb.fi open data API, every 5 s over 250 NM around Paris (D-23). See [data source](#data-source) and [data sources](data-sources.md).
- A live source whose collection is off is not stored: the API reads it on demand (live preview) for the dashboard, and the browser records what it receives in IndexedDB for two hours. The aircraft pages and the altitude profile read that record for a source that is not collected, and the database for one that is.
- The rules engine periodically evaluates the rules on the collected data.
- Generated alerts are stored in the database and shown on the dashboard.

## Design constraints

### Code

- Use object-oriented programming whenever possible. See [contributing](../CONTRIBUTING.md).
- Adding a business rule or the AI module must not require reworking what exists (NF-06).
- API endpoints check the caller's role before running a restricted operation (§VI.1.1).

### Data source

- The coverage of both sources depends on their collaborative receiver networks and is not geographically uniform: adsb.fi covers the ground of the airports poorly, OpenSky better. See [data sources](data-sources.md).
- adsb.fi (D-23): no account and no daily quota, one request per second from an address; a refused request (`400`, `401`, `403`, `404`, `429`) counts against the limit, so the collection then waits a minute. Its observations are kept 7 days.
- API access conditions (quotas, query frequency, authentication) must be checked and respected. The application must degrade cleanly when the source is unavailable or rate-limited.
- OpenSky quotas (REST API, checked on 2026-11-03): 400 credits per day anonymous, 4 000 per day for a registered account; authentication is OAuth2 client credentials only, with a token that expires after 30 minutes. A request on a bounding box of 25 square degrees or less costs 1 credit, 25 to 100 costs 2, 100 to 400 costs 3, more or a global request costs 4. Beyond the quota the API answers 429.
- Collection profiles (D-05), configured by environment variables, with a guard that refuses a configuration whose daily cost would exceed the quota:

  | Profile | Zone | Period | Credits per request | Credits per day |
  | --- | --- | --- | --- | --- |
  | High frequency | Île-de-France, about 12 square degrees | 30 s | 1 | 2 880 |
  | Low frequency | Metropolitan France, about 150 square degrees | 120 s | 3 | 2 160 |

- The collection is live only: it never reads historical data. A replay of past traffic is a separate mode (D-20, decided on 2026-11-13): the historical dataset is imported into PostgreSQL, where its aircraft carry the source `REJEU` and the collected ones `DIRECT` (OpenSky) or `ADSBFI`, and a shared simulated clock in the API replays it, running the rules engine as the clock goes by. A switch in the interface picks the source of what is shown: OpenSky, adsb.fi or the replay. See [historical data](historical-data.md#replay-mode).
- Data can contain missing or inconsistent fields, so it must be cleaned and validated before use.
- The application must stay accessible and stable during demonstrations, including when the source is temporarily unavailable (NF-04).

### Production

- All code lives in a single Git repository with an explicit branching strategy.
- The whole application can be launched through containers, with no manual dependency installation.
- The CI pipeline runs the automated tests on every code change.

## UML diagrams

The project sheet requires UML diagrams (step 2, deliverable 1) without listing them. The four below come from the specifications, and were validated with the supervising teacher on 2026-11-12.

| Diagram | Content | Status |
| --- | --- | --- |
| [Use cases](uml/use-cases.md) | Actors: Visitor, User, Supervisor, Scheduler, OpenSky | Validated |
| [Classes](uml/class-diagram.md) | Aircraft, Observation, Flight, Rule, Alert, User and reference classes | Validated |
| [Sequence](uml/sequence-alert.md) | "Detection and generation of an alert" scenario | Validated |
| [Components](uml/component-diagram.md) | Application architecture | Validated |

The diagrams are written in Mermaid, which GitHub renders directly.
