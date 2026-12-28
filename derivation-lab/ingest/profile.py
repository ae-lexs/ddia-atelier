"""Profile the raw files in data/raw/ and write reports/PROFILE.md.

Numbers and samples only, no recommendations. Reads the files, not the
database. One file is held in memory at a time. Timestamps are New York local
time without a zone, as published.
"""

import datetime as dt
import json
import pathlib

import polars as pl

RAW = pathlib.Path("data/raw")
SOURCES = json.loads(pathlib.Path("ingest/sources.json").read_text())["files"]
OUT = pathlib.Path("reports/PROFILE.md")
FILES = sorted(RAW / s["url"].rsplit("/", 1)[1] for s in SOURCES if s["url"].endswith(".parquet"))
ZONES = pl.read_csv(RAW / "taxi_zone_lookup.csv", null_values=[])

PU, DO = "tpep_pickup_datetime", "tpep_dropoff_datetime"
MONEY = ["fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge",
         "total_amount", "congestion_surcharge", "Airport_fee", "cbd_congestion_fee"]
CODES = ["VendorID", "passenger_count", "RatecodeID", "store_and_fwd_flag", "payment_type"]
QS = [("p1", .01), ("p5", .05), ("p25", .25), ("p50", .5), ("p75", .75), ("p95", .95), ("p99", .99), ("p99.9", .999)]
HOURS = [1, 2, 3, 4, 5, 6, 8, 10, 12, 18, 23, 24]

# When each column can be known. "Basis" quotes or paraphrases the TLC data dictionary.
KNOWN = [
    ("VendorID", "start", "the meter's provider; a property of the vehicle's equipment"),
    (PU, "start", "“when the meter was engaged”"),
    ("PULocationID", "start", "“zone in which the taximeter was engaged”"),
    ("passenger_count", "not stated", "“the number of passengers in the vehicle”; driver-reported, and the dictionary doesn't say when it is entered"),
    ("request_source", "start", "“origin of e-hail request”, which precedes the trip"),
    (DO, "end", "“when the meter was disengaged”"),
    ("DOLocationID", "end", "“zone in which the taximeter was disengaged”"),
    ("trip_distance", "end", "“elapsed trip distance”"),
    ("RatecodeID", "end", "“the final rate code in effect at the end of the trip”"),
    ("store_and_fwd_flag", "end", "whether the finished record was held before sending"),
    ("payment_type", "end", "“how the passenger paid”"),
    ("fare_amount", "end", "time-and-distance fare"),
    ("tip_amount", "end", "paid at the end"),
    ("tolls_amount", "end", "“total amount of all tolls paid in trip”"),
    ("total_amount", "end", "“total amount charged”"),
    ("extra", "end", "“miscellaneous extras and surcharges”; charged with the fare"),
    ("mta_tax", "end", "“triggered based on the metered rate in use”; charged with the fare"),
    ("improvement_surcharge", "end", "assessed “at the flag drop”, so computable at the start; charged with the fare"),
    ("congestion_surcharge", "end", "“total amount collected in trip”"),
    ("Airport_fee", "end", "depends only on the pickup zone, so computable at the start; charged with the fare"),
    ("cbd_congestion_fee", "end", "per-trip charge for entering the zone, which can happen after pickup"),
]

out = []


def w(line=""):
    out.append(line)


def fmt(v):
    if v is None:
        return "–"
    if isinstance(v, bool) or isinstance(v, str):
        return str(v).replace("|", "\\|")
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)


def table(headers, rows):
    w("| " + " | ".join(headers) + " |")
    w("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        w("| " + " | ".join(fmt(x) for x in r) + " |")
    w()


def pct(a, b, digits=2):
    return f"{100 * a / b:.{digits}f}%" if b else "n/a"


def month_of(f):
    y, m = map(int, f.stem.rsplit("_", 1)[1].split("-"))
    return dt.datetime(y, m, 1), dt.datetime(y + m // 12, m % 12 + 1, 1)


def checks(start, end):
    """name -> predicate for a row that can't be replayed, or is odd, as it stands."""
    ids = ZONES["LocationID"].to_list()
    dur = pl.col(DO) - pl.col(PU)
    return {
        "drop-off = pickup": pl.col(DO) == pl.col(PU),
        "drop-off before pickup": pl.col(DO) < pl.col(PU),
        "pickup before the file's month": pl.col(PU) < start,
        "pickup after the file's month": pl.col(PU) >= end,
        "duration over 6 h": dur > pl.duration(hours=6),
        "pickup or drop-off zone null": pl.col("PULocationID").is_null() | pl.col("DOLocationID").is_null(),
        "zone not in the lookup": ~pl.col("PULocationID").is_in(ids) | ~pl.col("DOLocationID").is_in(ids),
        "pickup zone 264 (Unknown)": pl.col("PULocationID") == 264,
        "pickup zone 265 (Outside of NYC)": pl.col("PULocationID") == 265,
        "drop-off zone 264 (Unknown)": pl.col("DOLocationID") == 264,
        "drop-off zone 265 (Outside of NYC)": pl.col("DOLocationID") == 265,
        "fare_amount < 0": pl.col("fare_amount") < 0,
        "total_amount < 0": pl.col("total_amount") < 0,
        "fare_amount = 0": pl.col("fare_amount") == 0,
        "fare_amount > 1,000": pl.col("fare_amount") > 1000,
        "trip_distance < 0": pl.col("trip_distance") < 0,
        "trip_distance = 0": pl.col("trip_distance") == 0,
        "trip_distance > 100 mi": pl.col("trip_distance") > 100,
    }


KEYS = {
    "VendorID, pickup, PU zone": ["VendorID", PU, "PULocationID"],
    "VendorID, pickup, drop-off, PU zone, DO zone": ["VendorID", PU, DO, "PULocationID", "DOLocationID"],
    "the 5 above + trip_distance, passenger_count": ["VendorID", PU, DO, "PULocationID", "DOLocationID", "trip_distance", "passenger_count"],
    "the 7 above + fare_amount, total_amount": ["VendorID", PU, DO, "PULocationID", "DOLocationID", "trip_distance", "passenger_count", "fare_amount", "total_amount"],
}
TRIP = KEYS["VendorID, pickup, drop-off, PU zone, DO zone"]


def rates(df, start, end):
    """Starts per second by minute; trips in progress sampled at every second. Replayable timestamps only."""
    span = int((end - start).total_seconds())
    since = lambda c: (pl.col(c) - start).dt.total_seconds()
    ok = df.select(since(PU).alias("s"), since(DO).alias("e")).filter(
        pl.col("s").is_between(0, span, closed="left") & (pl.col("e") > pl.col("s")))

    def per_slot(values, slots):
        """How many values fall in each slot 0..slots-1, empty slots included."""
        c = values.rename("k").to_frame().filter(pl.col("k") < slots).group_by("k").len()
        return pl.zeros(slots, pl.Int64, eager=True).scatter(c["k"], c["len"].cast(pl.Int64))

    per_min = per_slot(ok["s"] // 60, span // 60) / 60
    res = {"rows": ok.height, "per_sec": (per_min.mean(), per_min.median(), per_min.quantile(.95), per_min.max())}
    for name, cap in (("all", None), ("≤ 6 h", 6), ("≤ 3 h", 3)):
        t = ok if cap is None else ok.filter(pl.col("e") - pl.col("s") <= cap * 3600)
        n = (per_slot(t["s"], span) - per_slot(t["e"], span)).cum_sum()
        res[name] = (int(n.median()), int(n.max()))
    return res


def profile_file(f):
    start, end = month_of(f)
    df = pl.read_parquet(f)
    n = df.height
    r = {"file": f.name, "n": n, "schema": dict(df.schema), "nulls": df.null_count().row(0, named=True)}
    preds = checks(start, end)
    r["checks"] = df.select([p.fill_null(False).sum().alias(k) for k, p in preds.items()]).row(0, named=True)
    dur = df.select(((pl.col(DO) - pl.col(PU)).dt.total_seconds() / 60).alias("min"), "VendorID").filter(pl.col("min") > 0)
    r["dur_q"] = [dur["min"].quantile(q) for _, q in QS] + [dur["min"].max()]
    r["dur_over"] = [dur.filter(pl.col("min") > 60 * h).height for h in HOURS]
    r["dur_under"] = [dur.filter(pl.col("min") < x).height for x in (1, 2)]
    r["dur_n"] = dur.height
    r["dur_vendor"] = dur.group_by("VendorID").agg(
        *[(pl.col("min") > 60 * h).sum().alias(str(h)) for h in (6, 12, 23)]).sort("VendorID").rows()
    r["vendor"] = df.group_by("VendorID").agg(
        pl.len(), (pl.col(DO) == pl.col(PU)).sum().alias("eq"), (pl.col("fare_amount") < 0).sum().alias("neg")).sort("VendorID").rows()
    # Each key extends the one before, so rows that collide on it also collide on the
    # shorter one: only the previous step's colliding rows need testing.
    groups, rest, clash = {}, df, None
    for name, key in KEYS.items():
        rest = rest.with_columns(pl.len().over(key).alias("_n")).filter(pl.col("_n") > 1)
        groups[name] = (rest.height, rest["_n"].max() or 1)
        rest = rest.drop("_n")
        if key == TRIP:
            clash = rest
    r["keys"] = groups
    r["exact_extra"] = rest.height - rest.n_unique()
    # What the two rows of a colliding pair look like.
    two = clash.sort(TRIP + ["payment_type"]).group_by(TRIP, maintain_order=True).agg(
        pl.len().alias("n"), pl.col("payment_type"), pl.col("fare_amount"), pl.col("trip_distance"),
        pl.col("total_amount"), pl.col("RatecodeID")).filter(pl.col("n") == 2)
    a, b = (lambda c: pl.col(c).list.get(0)), (lambda c: pl.col(c).list.get(1))
    opposite = (a("fare_amount") == -b("fare_amount")) & (a("fare_amount") != 0)
    twice = (a("payment_type") == 0) & (b("payment_type") == 1) & ~opposite
    flex2 = (a("payment_type") == 0) & (b("payment_type") == 0) & ~opposite
    ratio = pl.col("total_amount").list.max() / pl.col("total_amount").list.min()
    r["pairs"] = two.select(
        flex2.sum().alias("flex2"), (flex2 & (a("fare_amount") == b("fare_amount"))).sum().alias("flex2_fare"),
        (flex2 & ((ratio - 2).abs() < 1e-9)).sum().alias("flex2_double"),
        (~opposite & ~twice & ~flex2).sum().alias("other"),
        pl.len().alias("pairs"), opposite.sum().alias("opposite"), twice.sum().alias("twice"),
        (twice & (pl.col("VendorID") == 1)).sum().alias("v1"),
        (twice & (a("fare_amount") == b("fare_amount"))).sum().alias("fare"),
        (twice & (a("trip_distance") == b("trip_distance"))).sum().alias("dist"),
        (twice & (b("RatecodeID") == 99)).sum().alias("rate99"),
        (twice & (a("total_amount") == b("total_amount"))).sum().alias("total")).row(0, named=True)
    r["card99"] = df.filter((pl.col("VendorID") == 1) & (pl.col("payment_type") == 1) & (pl.col("RatecodeID") == 99)).height
    # Negative fares: is there a row for the same trip with the opposite fare?
    neg = clash.filter(pl.col("fare_amount") < 0).select(TRIP + ["fare_amount"])
    pos = clash.filter(pl.col("fare_amount") > 0).select(TRIP + [(-pl.col("fare_amount")).alias("fare_amount")]).unique()
    r["neg_paired"] = neg.join(pos, on=TRIP + ["fare_amount"], how="semi", nulls_equal=True).height
    r["neg_pay"] = df.filter(pl.col("fare_amount") < 0).group_by("payment_type").len().sort("payment_type").rows()
    nul = ["passenger_count", "RatecodeID", "store_and_fwd_flag", "congestion_surcharge", "Airport_fee"]
    r["null_together"] = df.select(
        pl.all_horizontal(pl.col(c).is_null() for c in nul).sum().alias("all5"),
        pl.any_horizontal(pl.col(c).is_null() for c in nul).sum().alias("any5"),
        (pl.col("payment_type") == 0).sum().alias("flex"),
        (pl.all_horizontal(pl.col(c).is_null() for c in nul) & (pl.col("payment_type") == 0)).sum().alias("both")).row(0)
    r["micros"] = df.filter((pl.col(PU).dt.microsecond() != 0) | (pl.col(DO).dt.microsecond() != 0)).height
    r["rates"] = rates(df, start, end)
    r["spill"] = df.filter(pl.col(PU).is_between(start, end, closed="left") & (pl.col(DO) >= end)).height
    r["sums"] = df.select(pl.col("fare_amount").sum(), pl.col("total_amount").sum()).row(0)
    print(f"{f.name}: {n:,} rows", flush=True)
    return r


def column_stats(columns, total):
    rows, off_cent = [], 0
    for c in columns:
        s = pl.concat([pl.scan_parquet(f).select(c) if c in pl.read_parquet_schema(f)
                       else pl.scan_parquet(f).select(pl.lit(None, pl.String).alias(c)) for f in FILES]).collect()[c]
        num = s.dtype.is_numeric()
        # Everything below comes from one count per distinct value.
        if s.dtype == pl.Datetime:  # millions of distinct values: sorted runs are cheaper than a hash table
            vc = s.sort().rle().struct.unnest().rename({"value": "v"}).select("v", "len")
        else:
            vc = s.rename("v").to_frame().group_by("v").len()
        vals = vc.filter(pl.col("v").is_not_null()).sort("v").with_columns(pl.col("len").cum_sum().alias("cum"))
        filled = s.len() - s.null_count()
        if c in MONEY:
            cents = pl.col("v") * 100
            off_cent += vals.filter((cents - cents.round()).abs() > 1e-6)["len"].sum()
        q = [vals.filter(pl.col("cum") >= x * filled)["v"][0] for x in (.01, .5, .99)] if num else [None] * 3
        lo, hi = vals["v"][0], vals["v"][-1]
        top = "; ".join(f"{fmt(v) if v is not None else 'null'} ({k:,})" for v, k in
                        vc.sort(["len", "v"], descending=[True, False]).head(3).rows())
        rows.append((f"`{c}`", str(s.dtype).split("(")[0], pct(s.null_count(), total), vals.height,
                     lo if num else str(lo), hi if num else str(hi), *q, top))
    return rows, off_cent


def main():
    rs = [profile_file(f) for f in FILES]
    names = [r["file"].split("_")[-1].removesuffix(".parquet") for r in rs]
    total = sum(r["n"] for r in rs)
    columns = list(dict.fromkeys(c for r in rs for c in r["schema"]))
    by_name = {s["url"].rsplit("/", 1)[1]: s for s in SOURCES}

    def per_month(rows):
        """rows: (label, [one value per month]); adds the total and its share of all rows."""
        table(["", *names, "Total", "Share"], [(k, *v, sum(v), pct(sum(v), total, 4)) for k, v in rows])

    w("# PROFILE: NYC TLC yellow taxi trips, " + f"{names[0]} to {names[-1]}")
    w()
    w("Generated by `make profile` (`ingest/profile.py`) from the files `make fetch-data` puts in `data/raw/`. "
      "Numbers and samples only. Times are New York local time without a zone, as published; no clock change falls inside these months.")
    w()
    w("## 1. Files")
    w()
    table(["File", "Rows", "Bytes", "Columns", "Last modified by the TLC", "sha256 (first 12)"],
          [(r["file"], r["n"], by_name[r["file"]]["bytes"], len(r["schema"]), by_name[r["file"]]["last_modified"],
            by_name[r["file"]]["sha256"][:12]) for r in rs] + [("**Total**", total, sum(by_name[r["file"]]["bytes"] for r in rs), "", "", "")])
    w(f"Zone lookup: `taxi_zone_lookup.csv`, {ZONES.height} zones, columns {', '.join(f'`{c}`' for c in ZONES.columns)}. "
      "Zones 264 (Unknown) and 265 (Outside of NYC) are placeholders.")
    w()
    w("**Schema differences between months** (column → months that differ from the newest file):")
    w()
    ref, diffs = rs[-1]["schema"], []
    for r, m in zip(rs, names):
        for c in columns:
            a, b = r["schema"].get(c), ref.get(c)
            if a != b:
                diffs.append(f"- `{c}`: {m} has {a or 'no such column'}, {names[-1]} has {b or 'no such column'}")
    out.extend(diffs or ["- none"])
    w()
    w("## 2. Columns, all months together")
    w()
    w("Distinct and quantiles exclude nulls. Top: the 3 most frequent values with their row counts.")
    w()
    stats, off_cent = column_stats(columns, total)
    table(["Column", "Type", "Null", "Distinct", "Min", "Max", "p1", "p50", "p99", "Top"], stats)
    w(f"Rows with a fractional-second timestamp: {sum(r['micros'] for r in rs):,}. "
      f"Money values that aren't a whole number of cents: {off_cent:,}.")
    w()
    w("**Nulls that travel together.** `passenger_count`, `RatecodeID`, `store_and_fwd_flag`, `congestion_surcharge` and `Airport_fee`:")
    w()
    per_month([("all five null", [r["null_together"][0] for r in rs]), ("any of the five null", [r["null_together"][1] for r in rs]),
               ("payment_type = 0 (Flex Fare)", [r["null_together"][2] for r in rs]), ("all five null and payment_type = 0", [r["null_together"][3] for r in rs])])
    w("Null rate per month, for the columns that have nulls:")
    w()
    table(["Column", *names], [(f"`{c}`", *[pct(r["nulls"].get(c, r["n"]), r["n"]) for r in rs])
                               for c in columns if any(r["nulls"].get(c, r["n"]) for r in rs)])
    w("## 3. Rows that can't be replayed as they are, or look wrong")
    w()
    w("A row can appear in several lines.")
    w()
    per_month([(k, [r["checks"][k] for r in rs]) for k in rs[0]["checks"]] +
              [("exact duplicates (extra copies)", [r["exact_extra"] for r in rs]),
               ("picked up in the month, dropped off after it", [r["spill"] for r in rs])])
    w("By vendor, all months:")
    w()
    v = pl.DataFrame([x for r in rs for x in r["vendor"]], schema=["VendorID", "rows", "eq", "neg"], orient="row").group_by("VendorID").sum().sort("VendorID")
    table(["VendorID", "Rows", "Drop-off = pickup", "fare_amount < 0"], v.rows())
    w("### 3.1 Trip duration, before any cutoff")
    w()
    w("Rows with drop-off after pickup. Minutes:")
    w()
    table(["Month", *[q for q, _ in QS], "max"], [(m, *r["dur_q"]) for m, r in zip(names, rs)])
    w("Rows longer than:")
    w()
    per_month([(f"{h} h", [r["dur_over"][i] for r in rs]) for i, h in enumerate(HOURS)])
    w("Rows shorter than:")
    w()
    per_month([(f"{x} min", [r["dur_under"][i] for r in rs]) for i, x in enumerate((1, 2))])
    w("Long rows by vendor, all months:")
    w()
    v = pl.DataFrame([x for r in rs for x in r["dur_vendor"]], schema=["VendorID", "a", "b", "c"], orient="row").group_by("VendorID").sum().sort("VendorID")
    table(["VendorID", "> 6 h", "> 12 h", "> 23 h"], v.rows())
    w("### 3.2 Negative fares")
    w()
    w("“Paired”: another row has the same vendor, times and zones, and the opposite `fare_amount`.")
    w()
    neg = [r["checks"]["fare_amount < 0"] for r in rs]
    per_month([("fare_amount < 0", neg), ("of which paired", [r["neg_paired"] for r in rs])])
    p = pl.DataFrame([x for r in rs for x in r["neg_pay"]], schema=["payment_type", "rows"], orient="row").group_by("payment_type").sum().sort("payment_type")
    table(["payment_type of negative rows", "Rows"], p.rows())
    table(["Sum over all rows", *names], [("`fare_amount`", *[r["sums"][0] for r in rs]), ("`total_amount`", *[r["sums"][1] for r in rs])])
    w("## 4. What identifies a trip")
    w()
    w("The files have no trip id. For each combination, within each file: rows that share their combination with another row, and the largest group.")
    w()
    table(["Combination", *names, "Total", "Largest group"],
          [(k, *[r["keys"][k][0] for r in rs], sum(r["keys"][k][0] for r in rs), max(r["keys"][k][1] for r in rs)) for k in KEYS])
    w("### 4.1 Pairs of rows with the same vendor, times and zones")
    w()
    w("0/1 pair: one row has `payment_type` 0 (Flex Fare), the other 1 (credit card).")
    w()
    per_month([(label, [r["pairs"][k] for r in rs]) for label, k in (
        ("pairs", "pairs"), ("opposite fares (§3.2)", "opposite"), ("0/1 pair", "twice"), ("0/1, vendor 1", "v1"),
        ("0/1, same fare_amount", "fare"), ("0/1, same trip_distance", "dist"),
        ("0/1, RatecodeID 99 on the credit-card row", "rate99"), ("0/1, same total_amount", "total"),
        ("0/0 pair (both Flex Fare)", "flex2"), ("0/0, same fare_amount", "flex2_fare"),
        ("0/0, one total_amount exactly twice the other", "flex2_double"), ("any other pair", "other"))]
        + [("all vendor 1 credit-card rows with RatecodeID 99", [r["card99"] for r in rs])])
    span = pl.scan_parquet(FILES[0]).filter(pl.col("payment_type") == 0).filter(pl.len().over(TRIP) > 1).select(
        pl.col(PU).min().alias("a"), pl.col(PU).max().alias("b"), pl.len()).collect().row(0)
    w(f"The {names[0]} rows in 0/0 pairs ({span[2]:,}) were picked up between {span[0]} and {span[1]}.")
    w()
    w("Sample: 0/1 pairs from the newest month.")
    w()
    f = pl.read_parquet(FILES[-1])
    show = ["VendorID", PU, DO, "PULocationID", "DOLocationID", "payment_type", "request_source", "RatecodeID",
            "passenger_count", "trip_distance", "fare_amount", "extra", "total_amount"]
    x = f.filter(pl.col("VendorID") == 1).with_columns(
        pl.len().over(TRIP).alias("_n"), pl.col("payment_type").min().over(TRIP).alias("_p")).filter((pl.col("_n") == 2) & (pl.col("_p") == 0))
    table([f"`{c}`" for c in show], x.sort(TRIP + ["payment_type"]).select(show).head(6).rows())
    w("## 5. Load, in real time")
    w()
    w("Rows picked up inside the file's month with drop-off after pickup. Starts are counted per minute, over every minute of the month, "
      "and divided by 60. Trips in progress are counted at every second of the month, starting from none at 00:00 on the 1st; "
      "a trip is in progress from its pickup up to, not including, its drop-off.")
    w()
    table(["Month", "Rows", "Starts/s mean", "median", "p95", "max"], [(m, r["rates"]["rows"], *r["rates"]["per_sec"]) for m, r in zip(names, rs)])
    table(["Month", *[f"In progress, {k}: {s}" for k in ("all", "≤ 6 h", "≤ 3 h") for s in ("median", "max")]],
          [(m, *[x for k in ("all", "≤ 6 h", "≤ 3 h") for x in r["rates"][k]]) for m, r in zip(names, rs)])
    w("## 6. When each column can be known")
    w()
    w("From the [TLC data dictionary](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf) "
      "(2026-11-05), not from the data: the files only hold finished trips.")
    w()
    table(["Column", "Known at", "Basis"], [(f"`{c}`", k, b) for c, k, b in KNOWN])
    assert {c for c, _, _ in KNOWN} == set(columns), "KNOWN must cover every column"
    OUT.write_text("\n".join(out).rstrip() + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
