"""The pinned files as rows. Nothing is removed: second copies and negative amounts stay."""

import hashlib
import json
import pathlib

import polars as pl

RAW = pathlib.Path("data/raw")
SOURCES = json.loads(pathlib.Path("ingest/sources.json").read_text())["files"]
FILES = {s["url"][-15:-8]: (RAW / s["url"].rsplit("/", 1)[1], s["sha256"]) for s in SOURCES}
MONTHS = sorted(FILES)
PU, DO = "tpep_pickup_datetime", "tpep_dropoff_datetime"
MONEY = ["total_amount", "fare_amount", "congestion_surcharge"]
TIME = "%Y-%m-%d %H:%M:%S"


def check_pins():
    for path, sha in FILES.values():
        with open(path, "rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != sha:
                raise SystemExit(f"{path} doesn't match its pinned checksum; run make fetch-data")


def height(month):
    return pl.scan_parquet(FILES[month][0]).select(pl.len()).collect().item()


def rows(month, offset=0, limit=None):
    """record_id, then the columns version 1 uses, in file order."""
    return (pl.scan_parquet(FILES[month][0]).select("VendorID", "payment_type", PU, DO, *MONEY)
            .with_row_index("n", offset=1).slice(offset, limit).collect()
            .select(pl.format("{}/{}", pl.lit(month), pl.col("n").cast(pl.String).str.zfill(7)).alias("record_id"),
                    *MONEY, "VendorID", "payment_type",
                    pl.col(PU).dt.strftime(TIME).alias("pickup"), pl.col(DO).dt.strftime(TIME).alias("dropoff")))


def slices(size):
    return [(m, o, size) for m in MONTHS for o in range(0, height(m), size)]
