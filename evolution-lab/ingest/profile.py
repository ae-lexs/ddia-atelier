"""Profile the raw files in data/raw/ for this lab's questions and write reports/PROFILE.md.

Numbers and samples only, no recommendations. Money is compared in whole cents:
derivation-lab's profile found no value that isn't a whole number of cents.
The sentences that interpret a table are checked first (see `claim`), so a
change of months can't leave a false one behind.
"""

import json
import os
import pathlib
import statistics
import time

import polars as pl

RAW = pathlib.Path("data/raw")
OUT = pathlib.Path("reports/PROFILE.md")
SOURCES = json.loads(pathlib.Path("ingest/sources.json").read_text())["files"]
FILES = {s["url"][-15:-8]: (RAW / s["url"].rsplit("/", 1)[1], s) for s in SOURCES}
MONTHS = sorted(FILES)

SURCHARGES = ["congestion_surcharge", "Airport_fee", "cbd_congestion_fee"]
PARTS = ["fare_amount", "extra", "mta_tax", "tip_amount", "tolls_amount", "improvement_surcharge", *SURCHARGES]
MONEY = [*PARTS, "total_amount"]
NULLABLE = ["congestion_surcharge", "Airport_fee"]
PU, DO = "tpep_pickup_datetime", "tpep_dropoff_datetime"
SAME_TRIP = ["VendorID", PU, DO, "PULocationID", "DOLocationID"]
PAYMENT = {0: "0 Flex Fare", 1: "1 credit card", 2: "2 cash", 3: "3 no charge", 4: "4 dispute", 5: "5 unknown"}
SIZES = [("$0.01 to $0.99", 1, 99), ("$1.00 to $2.49", 100, 249), ("$2.50", 250, 250), ("$2.51 to $3.24", 251, 324),
         ("$3.25", 325, 325), ("$3.26 to $9.99", 326, 999), ("$10.00 to $99.99", 1000, 9999), ("$100.00 or more", 10000, 10**9)]
READS = 11
out = []


def w(line=""):
    out.append(line)


def table(head, rows):
    w("| " + " | ".join(head) + " |")
    w("|" + "---|" * len(head))
    for r in rows:
        w("| " + " | ".join(f"{x:,}" if isinstance(x, int) else str(x) for x in r) + " |")
    w()


def usd(cents):
    return "null" if cents is None else f"{cents / 100:,.2f}"


def pct(a, b):
    return f"{100 * a / b:.2f}%"


def change(new, old):
    return f"{100 * (new - old) / old:+.1f}%"


def claim(ok, text):
    if not ok:
        raise SystemExit(f"the data no longer supports: {text}")
    w(text)
    w()


def read_times():
    """Each round reads every column of every file into memory, one file at a time."""
    rounds = []
    for _ in range(READS):
        t = time.perf_counter()
        for m in MONTHS:
            pl.read_parquet(FILES[m][0])
        rounds.append(time.perf_counter() - t)
    return rounds


def load(month):
    df = pl.read_parquet(FILES[month][0])
    df = df.with_columns((pl.col(c) * 100).round().cast(pl.Int64) for c in MONEY)
    zero = [pl.col(c).fill_null(0) for c in PARTS]
    return df.with_columns(
        pl.any_horizontal(pl.col(c).is_null() for c in MONEY).alias("empty"),
        (pl.col("total_amount") - pl.sum_horizontal(zero)).alias("diff"),
        pl.sum_horizontal(pl.col(c).fill_null(0) for c in SURCHARGES).alias("surcharges"),
        pl.len().over(SAME_TRIP).alias("same"),
    )


def count(df, cond):
    return df.select(cond.sum()).item()


def by_month(label_rows, cells):
    """rows: one per label, a column per month and a total."""
    return [[label, *(vals := [cells[m][key] for m in MONTHS]), sum(vals)] for label, key in label_rows]


def main():
    times = read_times()
    add, empty, hist = {}, {}, {}
    groups, tops, sizes, samples = [], [], [], []
    bad, gap = pl.col("diff") != 0, pl.col("empty")
    for m in MONTHS:
        df = load(m)
        v1 = df.filter((pl.col("VendorID") == 1) & ~gap)
        add[m] = {
            "rows": df.height, "full": count(df, ~gap), "full_ok": count(df, ~gap & ~bad), "full_bad": count(df, ~gap & bad),
            "gap": count(df, gap), "gap_ok": count(df, gap & ~bad), "gap_bad": count(df, gap & bad),
            "all_ok": count(df, ~bad), "all_bad": count(df, bad),
            "over": count(df, ~gap & (pl.col("diff") > 0)), "under": count(df, ~gap & (pl.col("diff") < 0)),
            "gap_over": count(df, gap & (pl.col("diff") > 0)), "gap_under": count(df, gap & (pl.col("diff") < 0)),
            "gap_250": count(df, gap & (pl.col("diff") == 250)),
            "v1": v1.height, "v1_ok": count(v1, ~bad), "v1_inside": count(v1, pl.col("diff") == -pl.col("surcharges")),
            "net": df.filter(~gap)["diff"].sum(), "gap_net": df.filter(gap)["diff"].sum(),
            "gap_pay0": count(df, gap & (pl.col("payment_type") == 0)), "pay0": count(df, pl.col("payment_type") == 0),
        }
        empty[m] = {(c, k): count(df, e) for c in NULLABLE for k, e in (
            ("null", pl.col(c).is_null()), ("zero", pl.col(c) == 0), ("other", pl.col(c) != 0))}
        # A pair is two rows; derivation-lab's profile found no larger group.
        assert df["same"].max() <= 2
        twice = df.filter(pl.col("same") == 2)
        card = twice.group_by(SAME_TRIP).agg(
            (pl.col("payment_type").sort() == pl.Series([0, 1])).all().alias("ok"),
            pl.col("fare_amount").sort_by("payment_type").last().alias("fare"),
            pl.col("total_amount").sort_by("payment_type").last().alias("total"),
        ).filter((pl.col("VendorID") == 1) & pl.col("ok"))
        hist[m] = {
            "rows": df.height, "fare": df["fare_amount"].sum(), "total": df["total_amount"].sum(),
            "pairs": twice.height // 2, "v1_rows": count(df, pl.col("VendorID") == 1),
            "v1_pairs": count(twice, pl.col("VendorID") == 1) // 2, "v1_card": card.height,
            "v1_card_fare": card["fare"].sum(), "v1_card_total": card["total"].sum(),
            **{("null", c): df[c].null_count() for c in MONEY},
        }
        groups.append(df.filter(bad).group_by("empty", "VendorID", "payment_type").agg(pl.len().alias("n"), pl.col("diff").sum()))
        tops.append(df.filter(bad).group_by("empty", "VendorID", "diff").agg(pl.len().alias("n")))
        sizes.append({(g, name): count(df, (gap == g) & pl.col("diff").abs().is_between(lo, hi))
                      for g in (False, True) for name, lo, hi in SIZES})
        if m == MONTHS[-1]:
            for v, g in ((2, False), (1, False), (7, False), (2, True), (1, True), (6, True)):
                samples.append(df.filter((pl.col("VendorID") == v) & (gap == g) & (~bad if (v, g) == (2, False) else bad)).head(1))

    w(f"# PROFILE: does the money add up, {MONTHS[0]} to {MONTHS[-1]}")
    w()
    w("Generated by `make profile` (`ingest/profile.py`) from the raw files `make fetch-data` puts in `data/raw/`. Numbers and samples only. "
      "Columns, types, ranges and duplicates are in [derivation-lab's profile](../../derivation-lab/reports/PROFILE.md) and are not measured again. "
      "No row is removed: second copies and negative amounts are included.")
    w()
    w("**Difference** is `total_amount` minus the sum of the other nine money columns, in whole cents. Positive: the total is more than its parts.")
    w()

    w("## 1. Does the money add up?")
    w()
    w("A row with an empty money column can't be summed without deciding what empty means. Those rows are in section 2; this section has the rest.")
    w()
    head = ["", *MONTHS, "Total"]
    table(head, by_month([("rows", "rows"), ("all ten money columns present", "full"), ("of those, total = sum of the parts", "full_ok"),
                          ("of those, total ≠ sum", "full_bad"), ("total more than the parts", "over"), ("total less than the parts", "under"),
                          ("two columns empty (section 2)", "gap")], add))
    s = {k: sum(add[m][k] for m in MONTHS) for k in add[MONTHS[0]]}
    w(f"{pct(s['full_ok'], s['full'])} of the rows with all ten columns add up. The differences net to {usd(s['net'])} dollars.")
    w()
    w("**Size of the difference**, ignoring its sign, all months:")
    w()
    size = lambda g: [[name, n := sum(x[(g, name)] for x in sizes), pct(n, s["gap_bad" if g else "full_bad"])] for name, _, _ in SIZES]
    table(["Difference", "Rows", "Share"], size(False))

    g = pl.concat(groups).group_by("empty", "VendorID", "payment_type").agg(pl.col("n").sum(), pl.col("diff").sum()).sort("VendorID", "payment_type")
    t = pl.concat(tops).group_by("empty", "VendorID", "diff").agg(pl.col("n").sum()).sort(["n", "diff"], descending=True)
    w("**Where they come from**, all months:")
    w()
    who = lambda e: [[v, PAYMENT[p], n, usd(d)] for _, v, p, n, d in g.filter(pl.col("empty") == e).iter_rows()]
    table(["VendorID", "payment_type", "Rows that don't add up", "Sum of the differences ($)"], who(False))
    w("**The five most frequent differences per vendor:**")
    w()

    def top(e):
        x = t.filter(pl.col("empty") == e)
        return [[v, *[f"{usd(d)} ({n:,})" for d, n in x.filter(pl.col("VendorID") == v).select("diff", "n").head(5).iter_rows()]]
                for v in sorted(x["VendorID"].unique())]
    pad = lambda rows: [r + ["–"] * (6 - len(r)) for r in rows]
    table(["VendorID", "1st", "2nd", "3rd", "4th", "5th"], pad(top(False)))
    w("**Vendor 1:** the same rows under a second reading, where the three surcharges (`congestion_surcharge`, `Airport_fee`, `cbd_congestion_fee`) are already inside `extra`.")
    w()
    table(head, by_month([("vendor 1, all ten columns present", "v1"), ("total = sum of the nine parts", "v1_ok"),
                          ("total = sum without the three surcharges", "v1_inside")], add))
    claim(s["v1_inside"] == s["v1"], "Every vendor 1 row adds up under the second reading.")

    w("## 2. What does an empty value mean?")
    w()
    claim(all(empty[m][(c, "null")] == add[m]["gap"] for m in MONTHS for c in NULLABLE) and s["gap"] == s["gap_pay0"] == s["pay0"],
          "`congestion_surcharge` and `Airport_fee` are empty in the same rows, which are exactly the rows with `payment_type` 0. No other money column is ever empty.")
    table(["Column", "Value", *MONTHS, "Total"],
          [[f"`{c}`", name, *(v := [empty[m][(c, k)] for m in MONTHS]), sum(v)]
           for c in NULLABLE for name, k in (("null", "null"), ("zero", "zero"), ("any other value", "other"))])
    w("**If null is read as 0:**")
    w()
    table(head, by_month([("rows with the two columns empty", "gap"), ("add up", "gap_ok"), ("don't add up", "gap_bad"),
                          ("total more than the parts", "gap_over"), ("total less than the parts", "gap_under"), ("short by exactly $2.50", "gap_250")], add))
    w(f"{pct(s['gap_ok'], s['gap'])} of these rows add up. {pct(s['gap_250'], s['gap'])} are short by exactly $2.50, which is also the most frequent non-zero "
      f"`congestion_surcharge` where that column is present. The differences net to {usd(s['gap_net'])} dollars.")
    w()
    w("All rows together, null read as 0:")
    w()
    table(head, by_month([("add up", "all_ok"), ("don't add up", "all_bad")], add))
    w("**Size of the difference**, ignoring its sign, rows with the two columns empty, all months:")
    w()
    table(["Difference", "Rows", "Share"], size(True))
    table(["VendorID", "payment_type", "Rows that don't add up", "Sum of the differences ($)"], who(True))
    table(["VendorID", "1st", "2nd", "3rd", "4th", "5th"], pad(top(True)))

    w(f"**Samples**, {MONTHS[-1]}, one row per pattern:")
    w()
    table(["`VendorID`", "`payment_type`", *[f"`{c}`" for c in MONEY], "difference"],
          [[r["VendorID"], r["payment_type"], *[usd(r[c]) for c in MONEY], usd(r["diff"])] for x in samples for r in x.iter_rows(named=True)])

    w("## 3. What would a history check see?")
    w()
    w("In brackets, the change from the month before, where both counts are 100 or more.")
    w()

    def line(label, key, show):
        vals = [hist[m][key] for m in MONTHS]
        return [label, *[show(v) + ("" if i == 0 or vals[i - 1] < 100 or v < 100 else f" ({change(v, vals[i - 1])})") for i, v in enumerate(vals)]]
    n = lambda v: f"{v:,}"
    rows = [line("rows", "rows", n), line("sum of `fare_amount` ($)", "fare", usd), line("sum of `total_amount` ($)", "total", usd),
            line("pairs with the same vendor, times and zones", "pairs", n), line("vendor 1: rows", "v1_rows", n),
            line("vendor 1: pairs", "v1_pairs", n), ["vendor 1: pairs, one Flex Fare and one credit card", *[n(hist[m]["v1_card"]) for m in MONTHS]]]
    for c in MONEY:
        rows.append([f"null rate, `{c}`", *[pct(hist[m][("null", c)], hist[m]["rows"]) for m in MONTHS]])
    table(["Number", *MONTHS], rows)
    a, b, c = (hist[m] for m in MONTHS)
    rate = lambda h: h[("null", "Airport_fee")] / h["rows"]
    claim(c["pairs"] > 5 * b["pairs"] and c["v1_card"] > 1000 > a["v1_card"] + b["v1_card"] and c["rows"] < b["rows"] and c["fare"] < b["fare"]
          and abs(c["rows"] / b["rows"] - 1) < 0.1 and abs(c["fare"] / b["fare"] - 1) < 0.1,
          f"**Moves in {MONTHS[2]}:** the pairs, from {b['pairs']:,} to {c['pairs']:,}. Vendor 1 goes from {b['v1_pairs']:,} to {c['v1_pairs']:,}.")
    claim(abs(rate(c) - rate(b)) < abs(rate(b) - rate(a)) and all(h[("null", x)] == 0 for h in (a, b, c) for x in MONEY if x not in NULLABLE),
          f"**Doesn't show it:** row count and both sums fall in {MONTHS[2]}, and by less than 10%, although the second copies add to them. "
          f"The null rate changes less than it did the month before, and eight of the ten columns are never null.")
    w(f"**What the second copies add in {MONTHS[2]}:** the credit-card rows of those vendor 1 pairs are {c['v1_card']:,} rows ({pct(c['v1_card'], c['rows'])} of the month), "
      f"${usd(c['v1_card_fare'])} of `fare_amount` ({pct(c['v1_card_fare'], c['fare'])}) and ${usd(c['v1_card_total'])} of `total_amount` ({pct(c['v1_card_total'], c['total'])}).")
    w()
    claim(a["v1_pairs"] > 1000 and a["v1_card"] == 0 and b["v1_pairs"] < 10,
          f"**{MONTHS[0]} has vendor 1 pairs too:** {a['v1_pairs']:,}, none of them one Flex Fare and one credit card. They are the Flex Fare pairs in "
          "[derivation-lab's profile, section 4.1](../../derivation-lab/reports/PROFILE.md#41-pairs-of-rows-with-the-same-vendor-times-and-zones).")

    w("## 4. How big is the job?")
    w()
    size_mb = lambda m: FILES[m][0].stat().st_size
    table(["File", "Rows", "Bytes"], [[FILES[m][0].name, add[m]["rows"], size_mb(m)] for m in MONTHS]
          + [["**Total**", s["rows"], sum(size_mb(m) for m in MONTHS)]])
    warm = times[1:]
    table(["Reading all three files, every column, into memory", "Seconds"],
          [["first read", f"{times[0]:.2f}"], [f"next {len(warm)}, median", f"{statistics.median(warm):.2f}"], [f"next {len(warm)}, max", f"{max(warm):.2f}"]])
    w(f"[Protocol v1](../../docs/measurement-protocol.md) §2, client wall time, `polars` {pl.__version__}, {os.cpu_count()} CPUs. All {READS} reads, in order: "
      + ", ".join(f"{x:.2f}" for x in times) + " s. “First” is a new container; the VM's page cache is not dropped. "
      "One session, so no decision should rest on it. These times change from run to run; every other number in this report is a count and doesn't.")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(out).rstrip() + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
