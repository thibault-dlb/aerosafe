# OpenSky Network

Terms of use and access conditions of the data source. The project sheet sets the OpenSky Network as the data source (§4) but says nothing about its terms. Since 2026-11-20 the adsb.fi open data API is collected in parallel (D-23): the comparison of the two sources and the terms of adsb.fi are in [data sources](data-sources.md). Checking them is V-01 in [open points](open-points.md), from specifications §V.1, §VII.1 and §VII.3. Quotas and collection profiles are also summarised in [architecture](architecture.md#data-source).

Checked on 2026-11-06 from two official pages:

- the [General Terms of Use and Data License Agreement](https://opensky-network.org/about/terms-of-use);
- the [REST API documentation](https://openskynetwork.github.io/opensky-api/rest.html).

These terms can change: OpenSky announces changes by email to the account holder, and they apply 15 days later (§2 iii).

## Terms of use

Source: General Terms of Use and Data License Agreement.

| Topic | What the terms say | Consequence for AeroSafe |
| --- | --- | --- |
| Allowed use | The data may be used only for non-profit research and non-profit education (§1) | Allowed: AeroSafe is an educational project at IPSA, with no commercial use |
| Commercial use | Any use by a for-profit or commercial entity needs a written licence (§1) | Not applicable |
| Operational use of the REST API | Using the REST API "in any operational capacity", including an automated system, needs a written licence, even for a non-profit (§1, §3 vi) | **Settled (V-01).** AeroSafe collects automatically, but only for a course project that is never used operationally. The supervising teacher said (reported on 2026-11-20) that no licence is needed. If the use ever changes (a public or operational service), ask OpenSky (contact[at]opensky-network.org) |
| Accounts | Several accounts must not be registered, in particular to get more API credits (§3 v) | Each member uses their own account, none is shared (see [collection](#collection)) |
| Redistribution | The data must not be made available to anyone outside the people working on the project (§3 iii) | The repository is public since 2026-11-09 ([project terms](project-terms.md)), so collected data, database dumps and seed files built from real observations are never committed. Test data is synthetic |
| Privacy | In any publication, personally identifiable information and aircraft identifiers must be anonymised (§3 i) | Public material (a public page, slides shared outside the course) shows anonymised aircraft. For the defence, the supervising teacher said (reported on 2026-11-20) that no anonymisation is needed |
| Citation | Any publication using the data, including web pages and public presentations, must cite the paper below and be sent or linked to OpenSky (§4 i) | Cited in the deliverables and in the application |
| End of project | All copies of the data must be deleted once the work is over, with a reasonable delay (§4 ii) | The database and any data export are deleted after the defence |
| Warranty | The data is provided "as is", with no guarantee of accuracy, completeness or availability (§5 iv) | AeroSafe must cope with missing or wrong values and with the source being down (NF-04) |

Citation required by §4 i:

> Matthias Schäfer, Martin Strohmeier, Vincent Lenders, Ivan Martinovic, Matthias Wilhelm. *Bringing up OpenSky: A large-scale ADS-B sensor network for research.* ACM/IEEE International Conference on Information Processing in Sensor Networks, April 2014.

The website can be credited as well: "The OpenSky Network, https://opensky-network.org".

## Access

Source: REST API documentation.

| Access type | Credits per day | Time resolution |
| --- | --- | --- |
| Anonymous (no account) | 400 | 10 s |
| OpenSky account (API client) | 4 000 | 5 s |
| Active feeder (own ADS-B receiver) | 8 000 | 5 s; not applicable to AeroSafe |

- **Authentication.** OpenSky only accepts the OAuth2 client credentials flow; username and password are no longer accepted. An API client is created on the OpenSky account page, and its client ID and secret are exchanged for a token. The token expires after 30 minutes and must be renewed (a `401` means it has expired). The client ID and secret are secrets: they go in the `.env` file, never in Git ([contributing](../CONTRIBUTING.md)).
- **Rate limit.** When credits run out, OpenSky answers `429 Too Many Requests`. The header `X-Rate-Limit-Retry-After-Seconds` gives the wait in seconds, and `X-Rate-Limit-Remaining` the credits left.
- **History.** An account can query state vectors up to one hour back, anonymous access only the latest ones. AeroSafe does not use this: collection is live only ([architecture](architecture.md#data-source)).

### Credit cost

A call to `/api/states/all` costs credits depending on the area requested (bounding box, in square degrees: latitude range × longitude range).

| Area | Credits per call |
| --- | --- |
| Up to 25 sq° | 1 |
| 25 to 100 sq° | 2 |
| 100 to 400 sq° | 3 |
| Over 400 sq°, or the whole world | 4 |

## Fields used by the rules

Each state vector gives, among others, the fields below. They map to the `Observation` class of the [class diagram](uml/class-diagram.md) and are used by the [business rules](business-rules.md).

| OpenSky field | `Observation` attribute | Meaning | Unit |
| --- | --- | --- | --- |
| `time_position` | `positionAt` | Time of the last position update; empty if no position was received in the last 15 s | Unix seconds |
| `last_contact` | `lastContactAt` | Time of the last valid message of any kind | Unix seconds |
| `baro_altitude`, `geo_altitude` | `altitude` | Barometric and geometric altitude | m |
| `velocity` | `speed` | Speed over ground | m/s |
| `true_track` | `heading` | Heading, clockwise from north (0°) | ° |
| `on_ground` | `onGround` | True if the position comes from a surface position report | Boolean |

Both times must be stored: R1 uses `lastContactAt` and R2 `positionAt`. The rules also use `onGround` to ignore aircraft on the ground. The barometric altitude feeds `altitude`, and the geometric altitude only when the barometric one is missing (team decision of 2026-11-09, see [open points](open-points.md#team-decisions-pending-confirmation)).

### Cleaning

The collector (`services/collection/normalizer.py`) applies these rules before storing:

- a state vector is rejected only when its ICAO24 address is not 6 hexadecimal characters or its `last_contact` is missing; any other invalid field is stored empty, and the rules skip missing values;
- the ICAO24 address is lowercased and the callsign trimmed;
- a position is kept only with both coordinates in range and a `time_position` no later than `last_contact`; coordinates are rounded to 6 decimals;
- the heading is rounded to 2 decimals and 360 becomes 0; a negative speed or a value too large for its column is dropped;
- aircraft on the ground are stored, with `on_ground` true;
- the same aircraft twice in one answer keeps its most recent state, and a state vector already stored is ignored.

## Collection

The two collection profiles (Île-de-France every 30 s, metropolitan France every 120 s) are set in [architecture](architecture.md#data-source) (D-05). The OpenSky collection runs whatever adsb.fi does: each one has its own setting (`COLLECTION_OPENSKY_ENABLED`, `COLLECTION_ADSBFI_ENABLED`), pause and runs. The terms add these constraints, a team proposal to validate:

- **Each member uses their own OpenSky account.** Its client ID and secret stay in that member's `.env` file, never in the repository, and are not shared.
- **Only one instance collects with a given account at a time**, for example the demonstration machine. The high frequency profile uses 2 880 credits per day, so two instances at once with the same account would need 5 760 and exceed the 4 000 of the account.
- Members developing locally use anonymous access (400 credits, about 3 hours at one call every 30 s) or a demo dataset kept out of any public repository.
- Everything collected is stored in PostgreSQL, so the demonstration still works when OpenSky is down (NF-04).

Areas of the two profiles (team decision of 2026-11-09), as `lat_min,lat_max,lon_min,lon_max`, and both can be overridden in `.env`:

| Profile | Area | Square degrees | Credits per request |
| --- | --- | --- | --- |
| Île-de-France | `48.0,49.3,1.4,3.6` | 2.9 | 1 |
| Metropolitan France | `41.3,51.1,-5.2,9.6` | 145 | 3 |

Flights: an observation joins the open flight of its aircraft when at most 30 minutes separate it from the previous one and the callsign has not changed; otherwise the open flight is closed at its latest observation and a new one starts (D-06). Each cycle also closes the open flights whose latest observation is more than 30 minutes old. Origin and destination airports and the aircraft metadata (registration, model, airline) are not filled yet.
