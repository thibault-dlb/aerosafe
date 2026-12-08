# Dependencies and licences

The project keeps an up-to-date list of its dependencies and their licences (§V.1). Only libraries whose licence allows educational use and redistribution of the source code may be used (§VII.3).

This table lists what has been chosen so far. Check each licence against the exact version when it is adopted.

| Component | Purpose | Version | Licence |
| --- | --- | --- | --- |
| FastAPI | Backend API | see `src/api/uv.lock` | MIT |
| PostgreSQL | Database | 17 (target) | PostgreSQL License |
| PostGIS | Spatial extension for PostgreSQL (D-18) | 3.7 | GPL-2.0-or-later |
| SQLAlchemy | ORM | 2.0 (target) | MIT |
| asyncpg | Asynchronous PostgreSQL driver | see `src/api/uv.lock` | Apache-2.0 |
| Alembic | Database migrations | see `src/api/uv.lock` | MIT |
| GeoAlchemy2 | PostGIS types for SQLAlchemy and Alembic | 0.21 | MIT |
| python-ulid | Public identifiers | 4.1 | MIT |
| argon2-cffi | Password hashing | 25.1 | MIT |
| PyJWT | Access tokens | 2.15 | MIT |
| APScheduler | Periodic collection and rule evaluation | 3.11 | MIT |
| React | Frontend | 19 (target) | MIT |
| TypeScript | Frontend language | see `src/front/pnpm-lock.yaml` | Apache-2.0 |
| Vite | Frontend build tool | see `src/front/pnpm-lock.yaml` | MIT |
| Vitest, @vitest/coverage-v8 | Frontend unit tests and their coverage | see `src/front/pnpm-lock.yaml` | MIT |
| Testing Library (React, jest-dom) | Frontend component tests | see `src/front/pnpm-lock.yaml` | MIT |
| Playwright | Frontend end-to-end tests | see `src/front/pnpm-lock.yaml` | Apache-2.0 |
| pytest | Python tests | see `src/api/uv.lock` | MIT |
| pytest-asyncio | Async Python tests | see `src/api/uv.lock` | Apache-2.0 |
| pytest-cov | Python coverage | see `src/api/uv.lock` | MIT |
| pytest-xdist | Parallel Python tests | see `src/api/uv.lock` | MIT |
| ruff | Python linting and formatting | see `src/api/uv.lock` | MIT |
| Uvicorn | ASGI server | see `src/api/uv.lock` | BSD-3-Clause |
| Pydantic, pydantic-settings | Schemas and settings | see `src/api/uv.lock` | MIT |
| httpx | HTTP client, API tests | see `src/api/uv.lock` | BSD-3-Clause |
| Loguru | Logging | see `src/api/uv.lock` | MIT |
| uv | Python package manager | 0.13 locally; the API image starts from `ghcr.io/astral-sh/uv:python3.11-bookworm-slim` | Apache-2.0 or MIT |
| DuckDB | Reads the Parquet files of the PRC Data Challenge 2024 during the historical import | see `src/api/uv.lock` | MIT |
| NumPy | Applies the anomaly model to the trajectories | see `src/api/uv.lock` | BSD-3-Clause |
| PyTorch | Trains the models of the AI module, in `scripts/ai/` only | 2.7.1, declared in each script | BSD-3-Clause |
| scikit-learn | Classical detectors compared with the models, in `scripts/ai/` only | 1.6 or later, declared in each script | BSD-3-Clause |
| greenlet | Lets SQLAlchemy run its asynchronous sessions in the tests | see `src/api/uv.lock` | MIT AND PSF-2.0 |
| React Router | Frontend routing | see `src/front/pnpm-lock.yaml` | MIT |
| React DOM, @vitejs/plugin-react | Rendering and Vite integration of React | see `src/front/pnpm-lock.yaml` | MIT |
| fake-indexeddb | IndexedDB in the frontend unit tests, which run in jsdom | see `src/front/pnpm-lock.yaml` | Apache-2.0 |
| ESLint, typescript-eslint, eslint-plugin-react-hooks, eslint-plugin-react-refresh, globals | Frontend linting | see `src/front/pnpm-lock.yaml` | MIT |
| @types/node, @types/react, @types/react-dom | TypeScript type definitions | see `src/front/pnpm-lock.yaml` | MIT |
| jsdom | DOM for frontend unit tests | see `src/front/pnpm-lock.yaml` | MIT |
| pnpm | Frontend package manager | 12 | MIT |
| Nginx | Gateway and static file server | 1.27 | BSD-2-Clause |
| Docker, Docker Compose | Containers | Docker 29 and Compose 5 on the development computer; any Docker with Compose v2 | Apache-2.0 (Docker Engine); Docker Desktop has its own terms, free for education and small companies |
| Leaflet | Trajectory map, used directly without `react-leaflet` (D-01) | 1.9 | BSD-2-Clause |
| @types/leaflet | Leaflet type definitions | 1.9 | MIT |
| GSAP (with its ScrollTrigger plugin) | Scroll-driven scene of the home page | 3.15 | GSAP Standard "no charge" licence (free, also for commercial use, see https://gsap.com/standard-license) |

## Data source

OpenSky Network data remains subject to its own terms of use, which the project group must check and respect. See [project terms](project-terms.md).

## Reused code

External code reused in the project must be declared and attributed here.

| Source | Where it is used | Licence |
| --- | --- | --- |
| None yet | | |
