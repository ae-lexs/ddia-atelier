"""Golden records: a few stored records and what a correct reader must return for each.

`python -m service.golden make` picks them from the source and encodes them with
version 1. The expected values come from the source file, never from a reader.
Without an argument, it reads the committed records with the version SCHEMA names.
"""

import json
import pathlib
import sys

import polars as pl

from service import source, versions

FILE = pathlib.Path("golden/v1.json")
FIELDS = source.MONEY


def pick():
    """(why, row) for each golden record. Every rule names exactly one row."""
    df = pl.concat(source.rows(m) for m in source.MONTHS)
    c = pl.col
    first = lambda cond: df.filter(cond).sort("record_id").head(1)
    out = [
        ("an ordinary trip", first((c("payment_type") == 1) & (c("congestion_surcharge") == 2.5) & (c("total_amount") * 100 % 100 > 0))),
        ("null: the congestion surcharge wasn't recorded", first(c("congestion_surcharge").is_null())),
        ("zero: the congestion surcharge was recorded as 0", first((c("congestion_surcharge") == 0) & (c("total_amount") > 0))),
        ("zero: the whole trip was charged 0", first((c("total_amount") == 0) & (c("fare_amount") == 0) & c("congestion_surcharge").is_not_null())),
        ("a negative fare", first((c("fare_amount") < 0) & (c("congestion_surcharge") < 0))),
        ("the largest fare", df.sort(["fare_amount", "record_id"], descending=[True, False]).head(1)),
        ("the most negative total", df.sort(["total_amount", "record_id"]).head(1)),
    ]
    july = source.rows(source.MONTHS[-1]).filter(c("VendorID") == 1)
    zone = (pl.scan_parquet(source.FILES[source.MONTHS[-1]][0]).select("PULocationID", "DOLocationID").with_row_index("n", offset=1).collect()
            .select(pl.format("{}/{}", pl.lit(source.MONTHS[-1]), c("n").cast(pl.String).str.zfill(7)).alias("record_id"), "PULocationID", "DOLocationID"))
    key = ["pickup", "dropoff", "PULocationID", "DOLocationID"]
    twice = (july.join(zone, on="record_id").with_columns(pl.len().over(key).alias("n"), c("payment_type").sum().over(key).alias("p"))
             .filter((c("n") == 2) & (c("p") == 1)).sort([*key, "payment_type"]).head(2).select(df.columns))
    return out + [("one trip, first of two rows (Flex Fare)", twice.head(1)), ("one trip, second of two rows (credit card)", twice.tail(1))]


def dollars(x):
    return None if x is None else f"{x:.2f}"


def make():
    code, out = versions.VERSIONS["v1"](), []
    for why, df in pick():
        (rid, *values), = df.iter_rows()
        out.append({"why": why, "record_id": rid, "schema_version": code.number, "true_at_ny_local": values[-1],
                    "payload_hex": code.encode(*values).hex(), "expected": dict(zip(FIELDS, map(dollars, values)))})
    ids = [r["record_id"] for r in out]
    assert len(set(ids)) == len(ids), ids
    FILE.write_text(json.dumps({"note": "Money in US dollars, from the source file. null: not recorded. The time is New York local time, without a zone. "
                                        "record_id is a row in a pinned file, not a trip.", "records": out}, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {FILE}: {len(out)} records")


def encoded_by(code):
    """The same records, encoded by another writer: {record id: payload}. What it encodes comes
    from the committed version 1 bytes, so this needs neither the source files nor the store."""
    Trip, out = versions.VERSIONS["v1"]().Trip, {}
    for r in json.loads(FILE.read_text())["records"]:
        t = Trip.FromString(bytes.fromhex(r["payload_hex"]))
        out[r["record_id"]] = code.encode(*[getattr(t, f) if t.HasField(f) else None for f in FIELDS],
                                          t.vendor_id, t.payment_type, t.pickup_ny_local, t.dropoff_ny_local)
    return out


def check(code, payloads=None):
    """[(record id, why, field, expected, what the reader returned)] for every difference.
    Without `payloads`, the committed version 1 records are read."""
    wrong = []
    for r in json.loads(FILE.read_text())["records"]:
        try:
            got = [None if c is None else f"{c / 100:.2f}" for c in code.decode(payloads[r["record_id"]] if payloads else bytes.fromhex(r["payload_hex"]))]
        except Exception as e:
            got = [f"error: {type(e).__name__}"] * len(FIELDS)
        wrong += [(r["record_id"], r["why"], f, r["expected"][f], g) for f, g in zip(FIELDS, got) if g != r["expected"][f]]
    return wrong


def main():
    if sys.argv[1:] == ["make"]:
        return make()
    n = len(json.loads(FILE.read_text())["records"])
    wrong = check(versions.current())
    for w in wrong:
        print(*w, sep=" | ")
    print(f"{n} golden records, {len(wrong)} wrong values")
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
