# Installation and configuration

The application runs from the container stack (PostGIS, API, front and Nginx gateway), in development as in deployment.

## Requirements for the procedure

Source: project sheet step 8; specifications §VII.1, §VIII.2 and §IX.2 for the single-command and clean-machine requirements.

- The whole application is launched through containers (Docker), with no manual dependency installation.
- It runs from a single documented command, on a machine with no prior setup.
- The installation must succeed on a clean environment using only the documentation provided.

## Prerequisites

- Docker with Docker Compose.
- For development outside containers: Python 3.11+ with [uv](https://docs.astral.sh/uv/), and Node.js with [pnpm](https://pnpm.io/).

## Installation

1. Copy `.env.example` to `.env` and replace the passwords and `AUTH_JWT_SECRET`. The API refuses to start with the example JWT secret; generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Sign in with the default administrator account, a Supervisor created by the migrations: `admin@aerosafe.com`, password `admin`. This credential is public, so the first sign-in asks for a new password (migration `0063`): until it is chosen, the API refuses everything but the password change. An installation that already changed it is left as it is.
3. Other Supervisors: sign-up only creates User accounts, so promote one from the command line. The command asks for the password, or promotes the account if the e-mail is already registered:

   ```bash
   docker compose exec api python -m services.auth.cli chief@example.com
   ```

## Launch

```bash
docker compose up --build
```

The application is then available at `http://localhost:8888`. The API documentation is at `http://localhost:8888/api/docs`.

The API does not reload when you edit its code: restart it with `docker compose restart api`, or set `UVICORN_EXTRA_ARGS=--reload` in `.env` while you develop. PostgreSQL is published on `127.0.0.1:5432` only, so a tool such as `psql` or `pg_dump` on this machine reaches it, and the network does not.

## Development without containers

```bash
cd src/api && uv sync --all-groups && uv run uvicorn main:app --reload
cd src/front && pnpm install && pnpm dev
```

## Configuration

Secrets such as database credentials, API keys and environment variables are never committed. They are managed through an environment file excluded from version control (§V.2).

| Variable | Purpose | Required | Default |
| --- | --- | --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL administrator, used to create the application database | Yes | None |
| `DB_HOST`, `DB_PORT` | Where the API finds the database | Yes | `postgres`, `5432` in the template |
| `DB_USER`, `DB_PASS`, `DB_NAME` | Application database and its user, limited to reading and writing data | Yes | None |
| `DB_MIGRATION_USER`, `DB_MIGRATION_PASS` | Owner of the application database, used only to run the migrations | Yes | None |
| `AUTH_JWT_SECRET` | Secret that signs the access tokens: 32 characters at least, and not the value of `.env.example` | Yes | None (the example value is refused) |
| `AUTH_ACCESS_TOKEN_MINUTES`, `AUTH_REFRESH_TOKEN_DAYS` | Lifetime of the access token and of the refresh token | No | `15`, `7` |
| `AUTH_COOKIE_SECURE` | `true` behind HTTPS; `false` lets the refresh cookie work over plain HTTP | No | `false` |
| `AUTH_LOGIN_MAX_FAILURES`, `AUTH_LOGIN_MAX_FAILURES_PER_ADDRESS`, `AUTH_LOGIN_LOCK_MINUTES` | Throttling of failed logins: per e-mail and address, per address, and the lock in minutes | No | `5`, `50`, `15` |
| `UVICORN_EXTRA_ARGS` | Arguments added to the uvicorn command of the API container. `--reload` restarts the API when a source file changes, for development only: it empties the login counters and stops a collection in the middle of a cycle | No | Empty (no reload) |
| `FORWARDED_ALLOW_IPS` | Addresses whose `X-Forwarded-For` uvicorn trusts. `*` while the API port is not published; the address of the gateway otherwise | No | `*` |
| `COLLECTION_OPENSKY_ENABLED` | Starts the OpenSky collection. Keep `false` unless this instance is the only one to collect with this OpenSky account. `COLLECTION_ENABLED`, its former name, is still read and logged as deprecated | No | `false` |
| `COLLECTION_PROFILE` | `ILE_DE_FRANCE` (every 30 s, 1 credit) or `FRANCE` (every 120 s, 3 credits) | No | `ILE_DE_FRANCE` |
| `COLLECTION_FLIGHT_GAP_MINUTES` | Maximum gap between two observations of the same flight, for both sources | No | `30` |
| `OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET` | OAuth2 API client of your own OpenSky account; empty means anonymous access (400 credits a day) | No | Empty |
| `COLLECTION_ADSBFI_ENABLED` | Starts the adsb.fi collection, in parallel with OpenSky. No account; about 3.8 GB of observations a day, kept a week | No | `false` |
| `ADSBFI_CENTER`, `ADSBFI_RADIUS_NM` | Circle collected from adsb.fi: its centre (`lat,lon`) and its radius in nautical miles, 250 at most | No | `48.65,2.5`, `250` |
| `ADSBFI_PERIOD_SECONDS`, `ADSBFI_TIMEOUT_SECONDS` | Period of the adsb.fi collection (2 s at least) and time allowed to an answer (shorter than the period) | No | `5`, `4` |
| `ADSBFI_RETENTION_DAYS` | Days of adsb.fi observations kept; older ones are deleted every hour. `0` keeps everything | No | `7` |
| `RULES_EDGE_MARGIN_KM` | R1 and R2 say nothing about an aircraft last placed closer than this to the edge of the area of its source | No | `20` |
| `VITE_API_URL` | Public URL of the API, as seen from the browser | No | `http://localhost:8888/api` |

## Environments

The project covers development and deployment environments (step 8 of the [roadmap](../ROADMAP.md)).

| Environment | What runs | Settings |
| --- | --- | --- |
| Development | The container stack, or the API and the front outside containers (see above). `UVICORN_EXTRA_ARGS=--reload` reloads the API on every change | `.env` copied from `.env.example`; collections off by default |
| Continuous integration | The same stack, started from `.env.example` on a new GitHub runner at every push (job `stack`, see [testing](testing.md#continuous-integration)) | `.env.example` |
| Deployment | The same stack on one server, with the commands below | `.env` with its own secrets, the collections wanted on |

### Deploying on a server

The deployment uses the same `docker-compose.yaml` as the development: no other image, no other file.

1. On a server with Docker and Docker Compose, clone the repository and check out `main`.
2. Copy `.env.example` to `.env` and set new values for every password and for `AUTH_JWT_SECRET`. Turn on the collections wanted (`COLLECTION_ADSBFI_ENABLED`, `COLLECTION_OPENSKY_ENABLED`, only on one instance per OpenSky account). Set `VITE_API_URL` to the public address of the API.
3. Start the stack in the background: `docker compose up -d --build`. The API applies the migrations itself at each start (`alembic upgrade head`), then listens behind the gateway.
4. Sign in as the administrator and choose its new password at once (see [Installation](#installation)).
5. The gateway listens on port 8888 in HTTP. To open the application outside the server, put a reverse proxy with an HTTPS certificate in front of it; the gateway sends the client address to the API in `X-Forwarded-For`.

To update: `git pull`, then `docker compose up -d --build`. The data stay in the volume of PostgreSQL. The containers restart by themselves after a failure or a reboot of the server (`restart: unless-stopped`). To stop the application without losing anything, `docker compose stop`.

Back up the database with `pg_dump`, which reaches PostgreSQL on `127.0.0.1:5432`, for example once a day; the adsb.fi observations are kept a week only (`ADSBFI_RETENTION_DAYS`).

### Monitoring

| What | How |
| --- | --- |
| The containers | `docker compose ps`: each service has a health check and shows `healthy`. PostgreSQL answers `pg_isready`, the API `GET /health`, the gateway `GET /health` |
| The application from outside | `GET http://<server>:8888/health` answers `OK` (the gateway), without authentication: a monitoring service can call it every minute. The API answers its own `GET /health` inside the network of the stack, which its health check reads |
| The collection | The dashboard shows each collection, its last run, its number of aircraft and its errors (see the [user guide](user-guide.md)) |
| The logs | `docker compose logs -f api` (collection cycles, rules, AI module, refused requests), `docker compose logs gateway` (requests) |
| The disk | adsb.fi writes about 3.8 GB of observations a day, kept a week: watch the free space of the volume of PostgreSQL |

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| The API stops at once and its log names `AUTH_JWT_SECRET` | The example secret is still in `.env`: generate one (see [Installation](#installation)) |
| The API stops at once and its log names the OpenSky credits or the adsb.fi settings | The profile uses more than the 4 000 daily credits of an account, or an adsb.fi setting is out of bounds: see [Configuration](#configuration) |
| `docker compose up` says that port 8888 or 5432 is in use | Another program, often a PostgreSQL installed on the machine, uses it: stop it |
| The page opens but every request fails | `VITE_API_URL` does not give the address of the API as the browser sees it; change it and recreate the front (`docker compose up -d front`) |
| Every request answers 403 `Password change required` | The account still has its provisional password: choose a new one from the page that opens |
| The map stays empty | No collection is on for the source shown: turn one on in `.env`, or choose the replay (see the [user guide](user-guide.md)) |
| The OpenSky collection stops for hours | The credits of the day ran out and OpenSky answers 429: the collection waits for the delay given; use an account (`OPENSKY_CLIENT_ID`) or the adsb.fi collection |
| No anomaly score and no alert of the rule `IA` | The scores need 5 minutes of reports every 30 s or less: OpenSky with the profile `FRANCE` is never scored. See the [AI module](ai-module.md) |
| The containers stop when the computer runs out of memory | On Windows, Docker runs in WSL: give it more memory in `.wslconfig`, or turn off the adsb.fi collection |

The known defects and their workarounds are listed in [known issues](known-issues.md).
