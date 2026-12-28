"""Raw TLC months to core.trips rows: the loading rules of the README's Data section.

Every value comes out as text (or null), ready for COPY and for the replayer's
statements, next to typed pickup and drop-off times for scheduling.
"""

import datetime as dt
import hashlib
import json
import pathlib

import polars as pl

RAW = pathlib.Path("/lab/data/raw")
EXPECTED = json.loads(pathlib.Path("/lab/ingest/expected.json").read_text())
MONTHS = sorted(EXPECTED)          # the last one is replayed, the others are history
HISTORY, LIVE = MONTHS[:-1], MONTHS[-1]
MAX_HOURS = 6

PU, DO = "tpep_pickup_datetime", "tpep_dropoff_datetime"
SAME_TRIP = ["VendorID", PU, DO, "PULocationID", "DOLocationID"]
MONEY = {"fare_amount": "fare_amount", "extra": "extra", "mta_tax": "mta_tax", "tip_amount": "tip_amount",
         "tolls_amount": "tolls_amount", "improvement_surcharge": "improvement_surcharge",
         "total_amount": "total_amount", "congestion_surcharge": "congestion_surcharge",
         "airport_fee": "Airport_fee", "cbd_congestion_fee": "cbd_congestion_fee"}

START_COLS = ["pickup_at", "vendor_id", "pickup_zone", "passenger_count", "request_source"]
END_COLS = ["dropoff_at", "dropoff_zone", "rate_code", "payment_type", "store_and_fwd", "trip_distance", *MONEY]


def bounds(month):
    y, m = map(int, month.split("-"))
    return dt.datetime(y, m, 1), dt.datetime(y + m // 12, m % 12 + 1, 1)


def clean(month):
    """The month's rows after the loading rules, in pickup order, and the rows each rule removed."""
    start, end = bounds(month)
    df = pl.read_parquet(RAW / f"yellow_tripdata_{month}.parquet")
    if "request_source" not in df.columns:
        df = df.with_columns(pl.lit(None, pl.String).alias("request_source"))
    counts = {}
    for name, bad in (
        ("no_duration", pl.col(DO) <= pl.col(PU)),
        ("outside_month", (pl.col(PU) < start) | (pl.col(PU) >= end)),
        ("too_long", pl.col(DO) - pl.col(PU) > pl.duration(hours=MAX_HOURS)),
        ("negative", (pl.col("fare_amount") < 0) | (pl.col("total_amount") < 0)),
    ):
        before = df.height
        df = df.filter(~bad)
        counts[name] = before - df.height
    # Second copies: keep payment_type 0, then the lower total. The other columns only break ties.
    df = df.with_columns(pl.len().over(SAME_TRIP).alias("n"))
    twice = df.filter(pl.col("n") > 1).sort([*SAME_TRIP, "payment_type", "total_amount", "fare_amount", "trip_distance", "tip_amount"])
    once = twice.unique(SAME_TRIP, keep="first", maintain_order=True)
    counts["second_copy"] = twice.height - once.height
    df = pl.concat([df.filter(pl.col("n") == 1), once]).sort([PU, DO, "VendorID", "PULocationID", "DOLocationID"])
    counts["kept"] = df.height
    if counts != EXPECTED[month]:
        raise SystemExit(f"{month}: the loading rules gave {counts}, expected {EXPECTED[month]}")
    return df


def fare_cents(df):
    """Total fare in cents, from the source's floats, for checks."""
    return df.select((pl.col("fare_amount") * 100).round().cast(pl.Int64).sum()).item()


def rows(df, first_id):
    """trip_id, typed pickup/drop-off (_pu, _do), then every column as text."""
    text = lambda c: pl.col(c).cast(pl.String)
    ts = lambda c: pl.col(c).dt.strftime("%Y-%m-%d %H:%M:%S")
    cents = lambda c: (pl.col(c) * 100).round() / 100
    return df.with_row_index("trip_id", offset=first_id).select(
        pl.col("trip_id").cast(pl.Int64), pl.col(PU).alias("_pu"), pl.col(DO).alias("_do"),
        ts(PU).alias("pickup_at"), text("VendorID").alias("vendor_id"), text("PULocationID").alias("pickup_zone"),
        text("passenger_count"), pl.col("request_source"),
        ts(DO).alias("dropoff_at"), text("DOLocationID").alias("dropoff_zone"), text("RatecodeID").alias("rate_code"),
        text("payment_type"), pl.col("store_and_fwd_flag").replace_strict({"Y": "t", "N": "f"}, default=None).alias("store_and_fwd"),
        cents("trip_distance").cast(pl.Decimal(9, 2)).cast(pl.String).alias("trip_distance"),
        *[cents(src).cast(pl.Decimal(10, 2)).cast(pl.String).alias(col) for col, src in MONEY.items()],
    )


def prepared_file(month):
    """clean() and rows() for a month, with trip_id counted from 1, cached in data/prepared/.
    Returns the file. The cache name carries the source's and this file's checksums."""
    raw = (RAW / f"yellow_tripdata_{month}.parquet").open("rb")
    key = hashlib.file_digest(raw, "sha256").hexdigest()[:12] + hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest()[:12]
    path = pathlib.Path(f"/lab/data/prepared/{month}-{key}.parquet")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        for old in path.parent.glob(f"{month}-*.parquet"):
            old.unlink()
        df = clean(month)
        rows(df, 1).with_columns(pl.lit(fare_cents(df)).alias("_cents")).write_parquet(path)
    return path


def prepared(month):
    """(rows, total fare in cents) of a month."""
    df = pl.read_parquet(prepared_file(month))
    return df.drop("_cents"), df["_cents"][0]


def copy_rows(cur, df, options=""):
    """COPY rows() output into core.trips; written_at takes its default, now()."""
    cols = ["trip_id", *START_COLS, *END_COLS]
    with cur.copy(f"COPY core.trips ({', '.join(cols)}) FROM STDIN (FORMAT csv{options})") as copy:
        for part in df.select(cols).iter_slices(200_000):
            copy.write(part.write_csv(include_header=False).encode())
