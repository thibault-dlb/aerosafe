<div align="center">

<img src="docs/brand/aerosafe-logo.svg" alt="AeroSafe logo" width="120">

# AeroSafe

**Monitoring and analysis of aeronautical data**

Live traffic from the OpenSky Network and adsb.fi, business rules R1 to R5, alerts,<br>
trajectories on a map and the replay of historical traffic.

[![CI](https://github.com/thibault-dlb/aerosafe/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/thibault-dlb/aerosafe/actions/workflows/ci.yml)
[![CodeQL](https://github.com/thibault-dlb/aerosafe/actions/workflows/codeql.yml/badge.svg?branch=develop)](https://github.com/thibault-dlb/aerosafe/actions/workflows/codeql.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17%20%2B%20PostGIS-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

[Quick start](#quick-start) · [Features](#features) · [Architecture](#architecture) · [Documentation](#documentation) · [Team](#team)

</div>

> [!WARNING]
> AeroSafe is an educational project. It is not a certified air traffic surveillance or management system and must not be used operationally.

AeroSafe is the capstone project ("projet fil rouge") of the Software Engineering and DevOps course ("Génie Logiciel et Développement Opérationnel") at IPSA, academic year 2026-2027.

## Contents

- [Status](#status)
- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Everyday commands](#everyday-commands)
- [Going further](#going-further)
- [Tech stack](#tech-stack)
- [Documentation](#documentation)
- [Team](#team)

## Status

| Area | State |
| --- | --- |
| Live collection of OpenSky and adsb.fi, in parallel | ✅ Built, off by default on each instance |
| Live preview of a source that is not collected, recorded by the browser | ✅ Built |
| Rules R1 to R5 and alerts | ✅ Built |
| Aircraft lookup, flights, trajectories and their statistics | ✅ Built |
| Accounts and roles (User, Supervisor) | ✅ Built |
| Supervision dashboard | ✅ Built |
| Replay of historical traffic (PRC Data Challenge 2024) | ✅ Built |
| Web interface in French and English | ✅ Built |
| Continuous integration (lint, tests, Docker stack, end-to-end, CodeQL) | ✅ In place |
| Deployment and monitoring | ✅ Procedure for one server with Docker Compose, health checks, see [installation](docs/installation.md#deploying-on-a-server); no public server |
| AI module (optional bonus): anomaly score, measurement errors, comparison with the rules | ✅ Built, see [AI module](docs/ai-module.md) |

The steps and next actions are in the [roadmap](ROADMAP.md). Anything marked `TBD` in the documentation has not been decided or produced yet.

## Features

**Live traffic.** Two live sources collected in parallel: adsb.fi every 5 seconds over 250 NM around Paris, and OpenSky every 30 seconds over Île-de-France. When a collection is off, the dashboard still shows the traffic of the moment as a live preview, and the browser keeps its reports for two hours.

**Detection.** A business rules engine evaluates rules R1 to R5 at each collection (loss of contact, stale position, abnormal climb or descent rate, speed and heading changes) and stores an alert for each new situation, with its criticality.

**Supervision dashboard.** A full-screen map with every aircraft of the area moving smoothly, the active alerts, alerts per rule over 24 hours, 7 or 30 days, the state of the collection, and the follow of one aircraft with its altitude profile.

**Analysis.** Search an aircraft by ICAO24 address or registration, open its record, its flights and their trajectory with their statistics.

**Replay.** Historical traffic from the PRC Data Challenge 2024 replayed through the same rules, with a shared simulated clock, speeds ×1, ×10 and ×60, and a switch between OpenSky, adsb.fi and the replay.

**Accounts.** Sign-up, User and Supervisor roles, accounts created by a Supervisor with a provisional password, and the deletion of one's own account.

| Profile | What it can do |
| --- | --- |
| User | Look up and analyse aircraft and flights, read the dashboard |
| Supervisor | Everything a User does, plus the alerts, the rules, the accounts, the collection and the replay clock |

## Architecture

```mermaid
flowchart LR
    browser(["Browser"]) -->|"http://localhost:8888"| gateway["Nginx gateway"]
    gateway -->|"/"| front["Web interface<br/>React, TypeScript"]
    gateway -->|"/api"| api["API<br/>FastAPI, rules engine"]
    api --> db[("PostgreSQL 17<br/>PostGIS")]
    api -->|"collection or preview"| opensky["OpenSky Network"]
    api -->|"collection or preview"| adsbfi["adsb.fi"]
    browser -.->|"traffic of a source<br/>that is not collected"| idb[("IndexedDB<br/>in the browser")]
```

Four containers, started by one command. Only the gateway is open on the network; PostgreSQL is published on `127.0.0.1` for the tools of this machine. Details in [architecture](docs/architecture.md).

## Quick start

### 1. Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| [Docker](https://docs.docker.com/get-docker/) with Docker Compose | Compose v2 (`docker compose`) | Docker Desktop on Windows and macOS |
| Git | any | to clone the repository |
| Free ports | `8888` and `5432` | the application, and PostgreSQL on `127.0.0.1` |

Nothing else is needed: Python, Node.js and the database run in the containers.

### 2. Get the code

```bash
git clone https://github.com/thibault-dlb/aerosafe.git
cd aerosafe
```

### 3. Configure

Copy the environment template. The `.env` file is never committed.

```bash
cp .env.example .env              # Linux, macOS, Git Bash
```

```powershell
Copy-Item .env.example .env       # Windows PowerShell
```

Then edit `.env`:

| Variable | What to put |
| --- | --- |
| `POSTGRES_PASSWORD`, `DB_PASS`, `DB_MIGRATION_PASS` | Three passwords of your own, instead of `changeme` |
| `AUTH_JWT_SECRET` | A random secret of 32 characters or more. **The API refuses to start with the example value.** |

To generate the secret:

```bash
openssl rand -base64 48                                                             # Linux, macOS, Git Bash
```

```powershell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48))   # PowerShell 7.2+
```

Every other setting has a working default. The full list is in [installation and configuration](docs/installation.md#configuration).

### 4. Launch

```bash
docker compose up --build -d
```

The first build takes a few minutes. The API applies the database migrations when it starts. Check that the four containers are `healthy`:

```bash
docker compose ps
```

| Address | What |
| --- | --- |
| <http://localhost:8888> | The application |
| <http://localhost:8888/api/docs> | The API documentation (OpenAPI) |

### 5. Sign in

The migrations create a default Supervisor account:

| E-mail | Password |
| --- | --- |
| `admin@aerosafe.com` | `admin` |

This password is public: **the first sign-in asks you to choose a new one**, and nothing else works until you do.

Other accounts sign up from the home page and get the User role. To make one a Supervisor:

```bash
docker compose exec api python -m services.auth.cli chief@example.com
```

### 6. Turn on a live collection (optional)

The collections are off by default, so a fresh installation stores no live traffic: the dashboard shows the live preview instead. To store the traffic, run the rules and raise alerts, set in `.env`:

```dotenv
COLLECTION_ADSBFI_ENABLED=true      # no account needed; about 3.8 GB a day, kept 7 days
COLLECTION_OPENSKY_ENABLED=true     # with your own OpenSky account:
OPENSKY_CLIENT_ID=...               #   empty means anonymous access, 400 credits a day
OPENSKY_CLIENT_SECRET=...
```

then apply the change with `docker compose up -d`. Each OpenSky account has a daily credit budget: only one instance should collect with a given account at a time. See [OpenSky Network](docs/opensky.md) and [data sources](docs/data-sources.md).

## Everyday commands

| Task | Command |
| --- | --- |
| Start in the background | `docker compose up -d` |
| See the state of the containers | `docker compose ps` |
| Follow the logs of the API | `docker compose logs -f api` |
| Restart the API after a code change | `docker compose restart api` |
| Rebuild after a dependency change | `docker compose up --build -d` |
| Stop, keeping the data | `docker compose down` |
| Stop and **delete the database** | `docker compose down -v` |

The API does not reload by itself when its code changes. To develop with automatic reload, add `UVICORN_EXTRA_ARGS=--reload` to `.env`.

## Going further

<details>
<summary><b>Replay of historical traffic</b></summary>

The replay reads the PRC Data Challenge 2024 dataset, imported into PostgreSQL. Download one day (about 1.1 GB) or the whole year as described in [historical data](docs/historical-data.md), then, from `src/api`:

```powershell
$env:DB_HOST = "127.0.0.1"; $env:DB_PASS = "<password of DB_USER>"
uv run python -m services.historical.cli ..\..\data\prc2024 --area france-100km --from 2022-07-01 --to 2022-07-01 --dry-run
uv run python -m services.historical.cli ..\..\data\prc2024 --area france-100km --from 2022-07-01 --to 2022-07-01
```

Then choose **Rejeu** (*Replay*) in the top bar of the application.

</details>

<details>
<summary><b>Development without containers</b></summary>

Needs Python 3.11+ with [uv](https://docs.astral.sh/uv/), and Node.js 20 with [pnpm](https://pnpm.io/).

```bash
cd src/api && uv sync --all-groups && uv run uvicorn main:app --reload
cd src/front && pnpm install && pnpm dev
```

</details>

<details>
<summary><b>Tests</b></summary>

| Scope | Command | Where |
| --- | --- | --- |
| Python, unit and API tests | `./run_tests.ps1` or `./run_tests.sh` | repository root |
| Python, everything with coverage (needs a migrated database) | `uv run pytest` | `src/api` |
| Python lint and format | `uv run ruff check .` and `uv run ruff format --check .` | `src/api` |
| Frontend unit tests with coverage | `pnpm test:unit` | `src/front` |
| Frontend lint and types | `pnpm lint` and `pnpm typecheck` | `src/front` |
| End-to-end (the application must be running) | `pnpm test:e2e` | `src/front` |

Both unit suites fail below 80% coverage. The CI runs all of them on every push. See [testing](docs/testing.md).

</details>

## Tech stack

| Component | Technology |
| --- | --- |
| Data sources | OpenSky Network (set by the project sheet), and adsb.fi in parallel (D-23) |
| Backend | Python 3.11+, FastAPI, SQLAlchemy 2.0 (async), Alembic, APScheduler |
| Database | PostgreSQL 17 with PostGIS 3.7 (D-18) |
| Frontend | React 19, TypeScript, Vite, Leaflet used directly (D-01) |
| Browser storage | IndexedDB, for the traffic of a source that is not collected |
| Gateway | Nginx |
| Tests | pytest, Vitest, Testing Library, Playwright, with an 80% coverage threshold |
| CI | GitHub Actions and CodeQL |
| Containers | Docker Compose |
| AI module (bonus) | PyTorch to train, NumPy to run |

The reasons behind each choice are in [technology choices](docs/technology-choices.md), and the licences in [dependencies](docs/dependencies.md).

## Documentation

| Project | Design | Use and operation | Quality and terms |
| --- | --- | --- | --- |
| [Roadmap](ROADMAP.md) | [Architecture](docs/architecture.md) | [Installation and configuration](docs/installation.md) | [Testing](docs/testing.md) |
| [Requirements](docs/requirements.md) | [Data model](docs/data-model.md) | [User guide](docs/user-guide.md) | [Known issues](docs/known-issues.md) |
| [Business rules](docs/business-rules.md) | [Database conventions](docs/database-conventions.md) | [API](docs/api.md) | [Change requests](docs/change-requests.md) |
| [Open points](docs/open-points.md) | [Technology choices](docs/technology-choices.md) | [OpenSky Network](docs/opensky.md) | [Dependencies](docs/dependencies.md) |
| [Team work split](docs/team-split.md) | [Brand guidelines](docs/brand/brand-guidelines.md) | [Data sources](docs/data-sources.md) | [Project terms](docs/project-terms.md) |
| [Contributing](CONTRIBUTING.md) | [UML diagrams](docs/uml/component-diagram.md) | [Historical data](docs/historical-data.md) | |

> [!NOTE]
> The [project sheet](Fiche_projet_AeroSafe_IPSA.pdf) (Fiche de projet, in French) is the only source of truth and prevails over the English documentation of this repository. The [specifications](Cahier_Des_Charge_Projet_Fil_Rouge.pdf) (Cahier des charges, version 1.0, 14 September 2026) are a secondary document: what they add to the project sheet is not binding, and is flagged as such in the documentation.

## Team

Thibault, Jules, Yassine, Sacha and Louis-Amaury, supervised by Sirine SBOUI.

## Ownership and licence

No open-source licence has been chosen, and the supervising teacher said none is needed (reported on 2026-11-20). The project sheet says nothing about intellectual property. The terms in [project terms](docs/project-terms.md) come from the specifications and are informative only.
