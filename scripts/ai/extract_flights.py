# /// script
# requires-python = ">=3.11"
# dependencies = ["asyncpg>=0.30", "duckdb>=1.1"]
# ///
"""Extract the replayed history from PostgreSQL into parquet files, to train the anomaly model.

One file per month, holding one point every few seconds of each airborne flight: flight id, time
(epoch seconds), altitude (m), ground speed (m/s), true heading (degrees), latitude and
longitude, sorted by flight then time. The database is only read.

    uv run scripts/ai/extract_flights.py                  # the 12 months into data/ai/tracks
    uv run scripts/ai/extract_flights.py --months 8       # August only
    uv run scripts/ai/extract_flights.py --sample 10      # one flight in 10, every second,
                                                          # into data/ai/fine
    uv run scripts/ai/extract_flights.py --live           # the collected traffic, one file per
                                                          # day, into data/ai/live

`--live` keeps what the application deletes after 7 days (the adsb.fi observations). The collected
data stays on this machine and is deleted at the end of the project (docs/data-sources.md).

The connection uses DB_USER, DB_PASS and DB_NAME of the environment or of the `.env` file at the
root of the repository (or the one given with `--env-file`), on 127.0.0.1:5432.
"""

import argparse
import asyncio
import os
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import duckdb

ROOT = Path(__file__).resolve().parents[2]

QUERY = """
SELECT o."ID_VOL",
       extract(epoch FROM o."DT_DERNIER_CONTACT")::bigint,
       o."NB_ALTITUDE", o."NB_VITESSE", o."NB_CAP",
       ST_Y(o."GEO_POSITION"), ST_X(o."GEO_POSITION")
FROM "OBSERVATION" o
WHERE o."DT_DERNIER_CONTACT" >= $1 AND o."DT_DERNIER_CONTACT" < $2
  AND mod(extract(epoch FROM o."DT_DERNIER_CONTACT")::bigint, {step}) = 0
  AND NOT o."BL_AU_SOL" AND o."ID_VOL" IS NOT NULL AND o.deleted_at IS NULL
"""


# One flight in `{sample}`, every second. `OFFSET 0` keeps PostgreSQL reading the index of each
# flight instead of scanning the whole table.
SAMPLE_QUERY = """
SELECT o."ID_VOL",
       extract(epoch FROM o."DT_DERNIER_CONTACT")::bigint,
       o."NB_ALTITUDE", o."NB_VITESSE", o."NB_CAP",
       ST_Y(o."GEO_POSITION"), ST_X(o."GEO_POSITION")
FROM (SELECT "ID" FROM "VOL"
      WHERE "DT_DEBUT" >= $1 AND "DT_DEBUT" < $2 AND mod("ID", {sample}) = 0) v
CROSS JOIN LATERAL (
    SELECT * FROM "OBSERVATION"
    WHERE "ID_VOL" = v."ID" AND NOT "BL_AU_SOL" AND deleted_at IS NULL
    OFFSET 0
) o
"""

# Everything the live sources reported during one day, on the ground too: once the application has
# deleted it, nothing else can be read back.
LIVE_QUERY = """
SELECT o."ID_VOL",
       extract(epoch FROM o."DT_DERNIER_CONTACT")::bigint,
       o."NB_ALTITUDE", o."NB_VITESSE", o."NB_CAP",
       ST_Y(o."GEO_POSITION"), ST_X(o."GEO_POSITION"),
       extract(epoch FROM o."DT_POSITION")::bigint,
       o."BL_AU_SOL"::int, a."CD_ICAO24", s."CD_SOURCE_DONNEE"
FROM "OBSERVATION" o
JOIN "AERONEF" a ON a."ID" = o."ID_AERONEF"
JOIN "R_SOURCE_DONNEE" s ON s."ID" = a."ID_SOURCE_DONNEE"
WHERE o."DT_DERNIER_CONTACT" >= $1 AND o."DT_DERNIER_CONTACT" < $2
  AND s."CD_SOURCE_DONNEE" <> 'REJEU' AND o.deleted_at IS NULL
"""

TRACK_COLUMNS = {
    "flight_id": "INTEGER",
    "t": "BIGINT",
    "altitude": "FLOAT",
    "speed": "FLOAT",
    "heading": "FLOAT",
    "latitude": "FLOAT",
    "longitude": "FLOAT",
}
LIVE_COLUMNS = TRACK_COLUMNS | {
    "position_t": "BIGINT",
    "on_ground": "TINYINT",
    "icao24": "VARCHAR",
    "source": "VARCHAR",
}
# The replayed history is older than this: every later observation was collected.
FIRST_COLLECTION = datetime(2025, 1, 1, tzinfo=UTC)


def settings(env_file: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and not key.lstrip().startswith("#"):
                values[key.strip()] = value.split(" #")[0].strip()
    values.update({k: v for k, v in os.environ.items() if k.startswith("DB_")})
    return values


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    start = datetime(year, month, 1, tzinfo=UTC)
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=UTC)
    return start, end


def to_parquet(csv_path: Path, parquet_path: Path, columns: dict[str, str] = TRACK_COLUMNS) -> int:
    declared = ", ".join(f"'{name}': '{kind}'" for name, kind in columns.items())
    connection = duckdb.connect()
    connection.execute("SET memory_limit='3GB'")
    connection.execute(f"SET temp_directory='{(parquet_path.parent / 'tmp').as_posix()}'")
    partial = parquet_path.with_suffix(".partial")
    connection.execute(f"""
        COPY (
            SELECT * FROM read_csv(
                '{csv_path.as_posix()}', header=false, columns={{{declared}}})
            ORDER BY flight_id, t
        ) TO '{partial.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
    """)
    rows = connection.execute(
        f"SELECT count(*) FROM read_parquet('{partial.as_posix()}')"
    ).fetchone()[0]
    connection.close()
    partial.replace(parquet_path)
    return rows


def add_missing_rows(target: Path, other: Path) -> int:
    """Adds to `target` the rows of `other` it lacks, and returns how many `target` then has."""
    connection = duckdb.connect()
    connection.execute("SET memory_limit='1GB'")
    combined = target.with_suffix(".merged")
    connection.execute(f"""
        COPY (
            SELECT DISTINCT * FROM read_parquet(['{target.as_posix()}', '{other.as_posix()}'])
            ORDER BY flight_id, t
        ) TO '{combined.as_posix()}' (FORMAT parquet, COMPRESSION zstd)
    """)
    rows = connection.execute(
        f"SELECT count(*) FROM read_parquet('{combined.as_posix()}')"
    ).fetchone()[0]
    connection.close()
    combined.replace(target)
    return rows


async def export(connection, query: str, bounds, target: Path, columns=TRACK_COLUMNS) -> None:
    started = time.monotonic()
    target.parent.mkdir(parents=True, exist_ok=True)
    csv_path = target.with_suffix(".csv")
    await connection.copy_from_query(
        query, *bounds, output=str(csv_path), format="csv", timeout=None
    )
    rows = to_parquet(csv_path, target, columns)
    csv_path.unlink()
    size = target.stat().st_size / 1e6
    print(
        f"{target.name}: {rows:,} points, {size:,.0f} MB, {time.monotonic() - started:,.0f} s",
        flush=True,
    )


async def export_history(connection, args: argparse.Namespace) -> None:
    if args.sample:
        output = args.output or ROOT / "data" / "ai" / "fine"
        query = SAMPLE_QUERY.format(sample=int(args.sample))
    else:
        output = args.output or ROOT / "data" / "ai" / "tracks"
        query = QUERY.format(step=int(args.step))
    for month in args.months:
        target = output / f"{args.year}-{month:02d}.parquet"
        if target.exists():
            print(f"{target.name}: already there", flush=True)
            continue
        await export(connection, query, month_bounds(args.year, month), target)


async def export_live(connection, output: Path) -> None:
    """One file per day of collected traffic. A past day is written once; today's file is partial
    and written again until the day is over.

    A day written late may have lost reports to the purge: those the partial file already held are
    kept."""
    first = await connection.fetchval(
        'SELECT min("DT_DERNIER_CONTACT") FROM "OBSERVATION" WHERE "DT_DERNIER_CONTACT" >= $1',
        FIRST_COLLECTION,
    )
    if first is None:
        print("no collected traffic yet")
        return
    today = datetime.now(UTC).date()
    day: date = first.astimezone(UTC).date()
    while day <= today:
        final = output / f"{day}.parquet"
        partial = output / f"{day}-partial.parquet"
        if not final.exists():
            start = datetime(day.year, day.month, day.day, tzinfo=UTC)
            await export(
                connection,
                LIVE_QUERY,
                (start, start + timedelta(days=1)),
                partial if day == today else final,
                LIVE_COLUMNS,
            )
            if day < today and partial.exists():
                add_missing_rows(final, partial)
                partial.unlink()
        day += timedelta(days=1)


async def main(args: argparse.Namespace) -> int:
    values = settings(args.env_file)
    connection = await asyncpg.connect(
        host="127.0.0.1",
        port=int(values.get("DB_PORT", "5432")),
        user=values["DB_USER"],
        password=values["DB_PASS"],
        database=values["DB_NAME"],
    )
    try:
        if args.live:
            await export_live(connection, args.output or ROOT / "data" / "ai" / "live")
        else:
            await export_history(connection, args)
    finally:
        await connection.close()
    return 0


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--year", type=int, default=2022)
    parser.add_argument("--months", type=int, nargs="+", default=list(range(1, 13)))
    parser.add_argument("--step", type=int, default=5, help="seconds between two kept points")
    parser.add_argument("--sample", type=int, help="keep one flight in N, every second")
    parser.add_argument("--live", action="store_true", help="archive the collected traffic")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    return parser.parse_args()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_arguments())))
