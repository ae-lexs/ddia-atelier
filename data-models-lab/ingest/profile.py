"""Profile the raw files in data/raw/ and write reports/PROFILE.md.

Facts only: counts, rates, samples. Reads the files, not the databases, so it
needs nothing running. "Filled" means not empty: a field with at least one
character. Samples are the most frequent filled values, ties broken by value,
so the report is the same on every run over the same files.
"""

import collections
import json
import pathlib
import re
import tarfile

import polars as pl

RAW = pathlib.Path("data/raw")
MET = RAW / "MetObjects.csv"
AIC = RAW / "artic-api-data.tar.bz2"
OUT = pathlib.Path("reports/PROFILE.md")

# Chicago's `description` is CC BY 4.0 (everything else CC0): no values from it, ever.
AIC_EXCLUDED = {"description"}

out = []


def w(line=""):
    out.append(line)


def text(v, n=70):
    """One line, at most n characters; a value of only spaces is shown as such."""
    s = str(v)
    if s and not s.strip():
        return f"(only spaces: {len(s)})"
    s = s.replace("\r", "").replace("\n", "⏎")
    return s if len(s) <= n else s[: n - 1] + "…"


def cell(v, n=200):
    """text(), with `|` escaped for a Markdown table cell."""
    return text(v, n).replace("|", "\\|")


def pct(a, b):
    return f"{100 * a / b:.2f}%" if b else "n/a"


def table(headers, rows):
    w("| " + " | ".join(headers) + " |")
    w("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        w("| " + " | ".join(cell(x) if isinstance(x, str) else f"{x:,}" if isinstance(x, int) else str(x) for x in r) + " |")
    w()


def filled(c):
    return pl.col(c).is_not_null() & (pl.col(c).str.len_chars() > 0)


def pipes(c):
    return pl.col(c).fill_null("").str.count_matches("|", literal=True)


def top(df, c, k):
    return (
        df.filter(filled(c)).group_by(c).len()
        .sort(["len", c], descending=[True, False]).head(k).rows()
    )


def split_values(df, c):
    """One row per (load_row, value) for a |-delimited column, empty pieces dropped."""
    return (
        df.select("load_row", pl.col(c).str.split("|").alias("v")).filter(pl.col("v").is_not_null())
        .explode("v").with_columns(pl.col("v").str.strip_chars()).filter(pl.col("v") != "")
    )


# --------------------------------------------------------------------------- Met


def profile_met(manifest):
    raw = MET.read_bytes()
    with MET.open(encoding="utf-8-sig") as f:
        header_line = f.readline().rstrip("\r\n")
    df = pl.read_csv(MET, infer_schema=False, encoding="utf8")
    df = df.rename({c: c.lstrip("﻿") for c in df.columns}).with_row_index("load_row", offset=1)
    cols = [c for c in df.columns if c != "load_row"]
    n = df.height
    m = manifest.get("MetObjects.csv", {})

    w("## 1. The Met: `MetObjects.csv`")
    w()
    w(f"- Source: {m.get('url')} (repo commit `{m.get('repo_commit')}`, {m.get('repo_commit_date')})")
    w(f"- Downloaded: {m.get('downloaded_at')}")
    w(f"- File size: {len(raw):,} bytes; sha256 `{m.get('sha256')}` (matches the Git LFS pointer's oid)")
    w(f"- Starts with a UTF-8 byte-order mark: {'yes' if raw.startswith(b'\xef\xbb\xbf') else 'no'}")
    w(f"- Rows (CSV records, header excluded): {n:,}; physical lines in the file: {raw.count(b'\n'):,}")
    w(f"- Columns: {len(cols)}")
    w()
    w("Exact header (the byte-order mark removed):")
    w()
    w("```")
    w(header_line)
    w("```")
    w()

    w("### 1.1 Columns")
    w()
    w("Samples: up to 3 most frequent filled values, with their row counts. "
      "Spaces only: filled values with no character other than spaces, counted in Filled.")
    w()
    rows = []
    for c in cols:
        f = df.select(filled(c).sum()).item()
        sp = df.select((filled(c) & (pl.col(c).str.strip_chars() == "")).sum()).item()
        d = df.filter(filled(c)).select(pl.col(c).n_unique()).item()
        samples = "; ".join(f"{text(v, 40)} ({k:,})" for v, k in top(df, c, 3))
        rows.append([f"`{c}`", pct(f, n), sp, d, samples])
    table(["Column", "Filled", "Spaces only", "Distinct", "Samples"], rows)

    w("### 1.2 Multi-valued fields (`|` delimiter)")
    w()
    rows = []
    for c in cols:
        k = df.select((pipes(c) > 0).sum()).item()
        if k:
            mx = df.select(pipes(c).max()).item() + 1
            rows.append([f"`{c}`", k, pct(k, n), mx])
    table(["Column", "Rows with `\\|`", "% of rows", "Max values per cell"], rows)

    artist = [c for c in cols if c.startswith("Artist ")] + ["Constituent ID"]
    counts = df.select("load_row", "Object ID", *[pipes(c).alias(c) for c in artist], *[filled(c).alias(f"f:{c}") for c in artist])
    any_artist = pl.any_horizontal([pl.col(f"f:{c}") for c in artist])
    # Among the filled artist columns of a row: do they all have the same number of `|`?
    filled_counts = [pl.when(pl.col(f"f:{c}")).then(pl.col(c)) for c in artist]
    counts = counts.with_columns(
        any_artist.alias("any"),
        pl.max_horizontal(filled_counts).alias("hi"),
        pl.min_horizontal(filled_counts).alias("lo"),
        pl.max_horizontal([pl.col(c) for c in artist]).alias("hi_all"),
        pl.min_horizontal([pl.col(c) for c in artist]).alias("lo_all"),
    )
    with_artist = counts.filter(pl.col("any"))
    disagree = with_artist.filter(pl.col("hi") != pl.col("lo"))
    disagree_all = with_artist.filter(pl.col("hi_all") != pl.col("lo_all"))
    named = [c for c in artist if c != "Constituent ID"]
    fc_named = [pl.when(pl.col(f"f:{c}")).then(pl.col(c)) for c in named]
    disagree_named = with_artist.filter(pl.max_horizontal(fc_named) != pl.min_horizontal(fc_named))
    multi = with_artist.filter(pl.col("hi") > 0).height

    w("#### Artist columns as parallel lists")
    w()
    w(f"Artist columns ({len(artist)}): " + ", ".join(f"`{c}`" for c in artist) + ".")
    w()
    w(f"- Rows with any artist column filled: {with_artist.height:,} ({pct(with_artist.height, n)})")
    w(f"- Of those, rows with more than one artist (any `|` in a filled artist column): {multi:,}")
    w(f"- Rows where the filled artist columns disagree on the number of `|`: {disagree.height:,}")
    w(f"- Rows where all {len(artist)} artist columns, empty ones counted as 0 `|`, disagree: {disagree_all.height:,}")
    w(f"- The same check over the {len(named)} columns without `Constituent ID`, filled columns only: {disagree_named.height:,} rows disagree")
    w()
    if disagree.height:
        w("Disagreeing rows (filled columns only), first 15 by row: `|` count per column, `·` = empty.")
        w()
        rows = []
        for r in disagree.sort("load_row").head(15).iter_rows(named=True):
            rows.append([r["load_row"], r["Object ID"], *[(r[c] if r[f"f:{c}"] else "·") for c in artist]])
        table(["Row", "Object ID", *[c.removeprefix("Artist ") for c in artist]], rows)
        per_col = {c: disagree.filter(pl.col(f"f:{c}") & (pl.col(c) != pl.col("hi"))).height for c in artist}
        w("Columns with fewer `|` than the row's maximum, among the disagreeing rows:")
        w()
        table(["Column", "Rows"], [[f"`{c}`", k] for c, k in per_col.items() if k])

    w("### 1.3 Identifiers")
    w()
    oid_filled = df.select(filled("Object ID").sum()).item()
    oid_distinct = df.select(pl.col("Object ID").n_unique()).item()
    oid_int = df.select(pl.col("Object ID").cast(pl.Int64, strict=False).is_not_null().sum()).item()
    w(f"- `Object ID`: filled {oid_filled:,} of {n:,}, distinct {oid_distinct:,}, parse as integers {oid_int:,}: "
      f"{'unique' if oid_distinct == n == oid_filled else 'NOT unique'}")
    dup = df.filter(filled("Object Number")).group_by("Object Number").len().filter(pl.col("len") > 1)
    w(f"- `Object Number`: filled {df.select(filled('Object Number').sum()).item():,}, "
      f"distinct {df.filter(filled('Object Number')).select(pl.col('Object Number').n_unique()).item():,}; "
      f"{dup.height:,} values appear more than once, on {dup['len'].sum():,} rows")
    w()
    if dup.height:
        w("Duplicated `Object Number` values by row count, top 15:")
        w()
        dist = dup.group_by("len").len("values").sort("len").rows()
        table(["Object Number", "Rows"], [[v, k] for v, k in dup.sort(["len", "Object Number"], descending=[True, False]).head(15).rows()])
        w("How many rows share one `Object Number`:")
        w()
        table(["Rows per value", "Values"], dist)

    w("### 1.4 `Credit Line`")
    w()
    cl = "Credit Line"
    cl_filled = df.select(filled(cl).sum()).item()
    w(f"Filled {cl_filled:,} ({pct(cl_filled, n)}), distinct {df.filter(filled(cl)).select(pl.col(cl).n_unique()).item():,}.")
    w()
    table(["#", "Credit Line", "Rows"], [[i + 1, v, k] for i, (v, k) in enumerate(top(df, cl, 30))])
    patterns = [
        ("contains `Gift of`", pl.col(cl).str.contains("Gift of", literal=True)),
        ("contains `Bequest of`", pl.col(cl).str.contains("Bequest of", literal=True)),
        ("contains `Purchase`", pl.col(cl).str.contains("Purchase", literal=True)),
        ("contains `Fund`", pl.col(cl).str.contains("Fund", literal=True)),
        ("ends with a 4-digit year (`\\d{4}` before optional trailing space)", pl.col(cl).str.contains(r"\d{4}\s*$")),
    ]
    w("Pattern counts (case-sensitive; one row can match several):")
    w()
    rows = []
    for label, expr in patterns:
        k = df.select(expr.fill_null(False).sum()).item()
        rows.append([label, k, pct(k, n), pct(k, cl_filled)])
    table(["Pattern", "Rows", "% of all rows", "% of filled"], rows)

    w("### 1.5 `Constituent ID`")
    w()
    ci = "Constituent ID"
    ci_filled = df.select(filled(ci).sum()).item()
    non_digit = df.select((filled(ci) & pl.col(ci).str.contains(r"[^0-9]")).sum()).item()
    with_pipe = df.select((pipes(ci) > 0).sum()).item()
    many = filled(ci) & (pipes("Artist Display Name") > 0)
    one = filled(ci) & (pipes("Artist Display Name") == 0)
    n_many = df.select(many.sum()).item()
    w(f"- Rows with `Constituent ID` filled: {ci_filled:,}")
    w(f"- Filled values with a character other than a digit: {non_digit:,}; values containing `|`: {with_pipe:,}")
    w(f"- Rows where `Artist Display Name` holds more than one value (has `|`) and `Constituent ID` is filled: {n_many:,}. "
      "In these rows `Constituent ID` is one string of digits, with no delimiter between the IDs.")
    w()
    w("Samples, first 5 such rows by row:")
    w()
    ex = df.filter(many).sort("load_row").head(5)
    table(["Row", "Object ID", "Constituent ID", "Artist Display Name"],
          [[r["load_row"], r["Object ID"], r[ci], r["Artist Display Name"]] for r in ex.iter_rows(named=True)])

    single = df.filter(one)
    per = single.group_by(ci).len().sort(["len", ci], descending=[True, False])
    name_of = dict(single.group_by(ci, "Artist Display Name").len()
                   .sort(["len", "Artist Display Name"], descending=[True, False])
                   .group_by(ci, maintain_order=True).first().select(ci, "Artist Display Name").rows())
    multi_distinct = df.filter(many).select(pl.col(ci).n_unique()).item()
    w(f"Rows with one artist (no `|` in `Artist Display Name`): {single.height:,}, with {per.height:,} distinct `Constituent ID` values. "
      f"The {n_many:,} multi-artist rows hold {multi_distinct:,} distinct `Constituent ID` strings. "
      f"Distinct `Constituent ID` values over all rows: {df.filter(filled(ci)).select(pl.col(ci).n_unique()).item():,}.")
    w()
    w("Works per constituent, one-artist rows only, top 20 (name: the most frequent `Artist Display Name` for that ID):")
    w()
    table(["#", "Constituent ID", "Name", "Works"], [[i + 1, v, name_of.get(v, ""), k] for i, (v, k) in enumerate(per.head(20).rows())])
    s = per["len"]
    qs = [0.5, 0.75, 0.9, 0.95, 0.99, 0.999]
    w("Distribution of works per constituent, one-artist rows only:")
    w()
    table(["min", *[f"p{q * 100:g}" for q in qs], "max", "mean"],
          [[s.min(), *[f"{s.quantile(q, 'nearest'):,}" for q in qs], s.max(), f"{s.mean():.2f}"]])
    once = per.filter(pl.col("len") == 1).height
    w(f"Constituents with exactly one work: {once:,} ({pct(once, per.height)}).")
    w()

    w("### 1.6 Dates")
    w()
    rows = []
    d = df.select("load_row", "Object ID", "Object Date",
                  *[pl.col(c) for c in ("Object Begin Date", "Object End Date")],
                  *[pl.col(c).str.strip_chars().cast(pl.Int64, strict=False).alias(f"i:{c}") for c in ("Object Begin Date", "Object End Date")])
    for c in ("Object Begin Date", "Object End Date"):
        f = d.select(filled(c).sum()).item()
        bad = d.filter(filled(c) & pl.col(f"i:{c}").is_null()).height
        neg = d.filter(pl.col(f"i:{c}") < 0).height
        rows.append([f"`{c}`", f, bad, d[f"i:{c}"].min(), d[f"i:{c}"].max(), neg])
    table(["Column", "Filled", "Filled but not an integer", "Min", "Max", "Negative (BCE)"], rows)
    for c in ("Object Begin Date", "Object End Date"):
        for label, asc in (("lowest", False), ("highest", True)):
            ex = d.filter(pl.col(f"i:{c}").is_not_null()).sort([f"i:{c}", "load_row"], descending=[asc, False]).head(3)
            w(f"- `{c}`, {label} 3: " + "; ".join(f"Object ID {r['Object ID']}: {r[f'i:{c}']:,} (Object Date “{text(r['Object Date'], 50)}”)" for r in ex.iter_rows(named=True)))
    w()
    inv = d.filter(pl.col("i:Object Begin Date") > pl.col("i:Object End Date"))
    w(f"Rows where begin > end: {inv.height:,}. First 15 by row:")
    w()
    table(["Row", "Object ID", "Object Date", "Begin", "End"],
          [[r["load_row"], r["Object ID"], r["Object Date"] or "", r["i:Object Begin Date"], r["i:Object End Date"]] for r in inv.sort("load_row").head(15).iter_rows(named=True)])

    w("### 1.7 Geography")
    w()
    geo_levels = [c for c in ("City", "State", "County", "Country", "Region", "Subregion", "Locale", "Locus", "Excavation", "River") if c in cols]
    geo = (["Geography Type"] if "Geography Type" in cols else []) + geo_levels
    table(["Column", "Filled", "% of rows", "Distinct"],
          [[f"`{c}`", (k := df.select(filled(c).sum()).item()), pct(k, n), df.filter(filled(c)).select(pl.col(c).n_unique()).item()] for c in geo])
    lv = df.select(pl.sum_horizontal([filled(c).cast(pl.Int32) for c in geo_levels]).alias("levels"))
    w(f"Levels counted: {', '.join(f'`{c}`' for c in geo_levels)} (`Geography Type` not counted). "
      f"Rows with more than one level filled: {lv.filter(pl.col('levels') > 1).height:,} ({pct(lv.filter(pl.col('levels') > 1).height, n)}).")
    w()
    table(["Levels filled", "Rows", "% of rows"], [[k, c, pct(c, n)] for k, c in lv.group_by("levels").len().sort("levels").rows()])

    w("### 1.8 `Tags`")
    w()
    tag_cols = [c for c in ("Tags", "Tags AAT URL", "Tags Wikidata URL") if c in cols]
    tags = split_values(df, "Tags")
    w(f"- Rows with `Tags` filled: {df.select(filled('Tags').sum()).item():,} ({pct(df.select(filled('Tags').sum()).item(), n)})")
    w(f"- Distinct tags: {tags.select(pl.col('v').n_unique()).item():,}; (row, tag) pairs: {tags.height:,}")
    w()
    tt = tags.group_by("v").len().sort(["len", "v"], descending=[True, False]).head(20).rows()
    table(["#", "Tag", "Rows"], [[i + 1, v, k] for i, (v, k) in enumerate(tt)])
    tc = df.select("load_row", "Object ID", *[pipes(c).alias(c) for c in tag_cols], *[filled(c).alias(f"f:{c}") for c in tag_cols])
    tc = tc.filter(pl.any_horizontal([pl.col(f"f:{c}") for c in tag_cols]))
    fc = [pl.when(pl.col(f"f:{c}")).then(pl.col(c)) for c in tag_cols]
    tc = tc.with_columns(pl.max_horizontal(fc).alias("hi"), pl.min_horizontal(fc).alias("lo"),
                         pl.sum_horizontal([pl.col(f"f:{c}").cast(pl.Int32) for c in tag_cols]).alias("nf"))
    w(f"Parallel lists across {', '.join(f'`{c}`' for c in tag_cols)}:")
    w()
    w(f"- Rows with any of them filled: {tc.height:,}")
    w(f"- Rows with all {len(tag_cols)} filled: {tc.filter(pl.col('nf') == len(tag_cols)).height:,}")
    w(f"- Rows where the filled ones disagree on the number of `|`: {tc.filter(pl.col('hi') != pl.col('lo')).height:,}")
    w()
    bad = tc.filter(pl.col("hi") != pl.col("lo")).sort("load_row").head(10)
    if bad.height:
        table(["Row", "Object ID", *tag_cols],
              [[r["load_row"], r["Object ID"], *[(r[c] if r[f"f:{c}"] else "·") for c in tag_cols]] for r in bad.iter_rows(named=True)])
    return n


# --------------------------------------------------------------------------- Chicago


def nonempty(v):
    return v not in (None, "", [], {})


def kind(v):
    return {type(None): "null", bool: "bool", int: "int", float: "float", str: "string", list: "list", dict: "object"}[type(v)]


def profile_aic(manifest):
    m = manifest.get("artic-api-data.tar.bz2", {})
    types = collections.Counter()
    sizes = collections.Counter()
    other = []
    fields = {t: collections.defaultdict(lambda: [0, 0, collections.Counter()]) for t in ("artworks", "agents")}
    samples = collections.defaultdict(list)
    info = None
    with tarfile.open(AIC, "r|bz2") as tar:
        for mem in tar:
            if not mem.isfile():
                continue
            parts = pathlib.PurePosixPath(mem.name).parts
            i = parts.index("json") if "json" in parts else -1
            if i >= 0 and len(parts) == i + 3 and parts[-1].endswith(".json"):
                t = parts[i + 1]
                types[t] += 1
                sizes[t] += mem.size
                if t in fields:
                    rec = json.load(tar.extractfile(mem))
                    for k, v in rec.items():
                        f = fields[t][k]
                        f[0] += 1
                        f[1] += nonempty(v)
                        f[2][kind(v)] += 1
                        if t == "artworks" and k not in AIC_EXCLUDED and re.search(r"provenance|credit|artist", k) \
                                and nonempty(v) and len(samples[k]) < 3:
                            samples[k].append((rec.get("id"), v))
            else:
                other.append((mem.name, mem.size))
                if parts[-1] == "info.json":
                    info = json.load(tar.extractfile(mem))

    w("## 2. Art Institute of Chicago: bulk dump")
    w()
    w(f"- Source: {m.get('url')} (Last-Modified {m.get('headers', {}).get('Last-Modified')})")
    w(f"- Downloaded: {m.get('downloaded_at')}")
    w(f"- File size: {m.get('bytes', AIC.stat().st_size):,} bytes; sha256 `{m.get('sha256')}`")
    w(f"- Layout: one JSON file per record, `json/<entity type>/<id>.json`, read straight from the tarball (not extracted, not loaded).")
    w(f"- License: CC0 except `description` (CC BY 4.0), whose values this report never shows.")
    w()
    w("### 2.1 Entity types")
    w()
    table(["Entity type", "Records", "Uncompressed bytes"], [[t, k, sizes[t]] for t, k in sorted(types.items(), key=lambda x: (-x[1], x[0]))])
    w(f"Total records: {sum(types.values()):,} across {len(types)} types.")
    w()
    if other:
        w("Other files in the tarball:")
        w()
        git = [(p, s) for p, s in other if "/.git/" in p]
        rest = sorted((p, s) for p, s in other if "/.git/" not in p)
        rows = [[p, s] for p, s in rest]
        if git:
            rows.append([f"`.git/` folder: {len(git):,} files", sum(s for _, s in git)])
        table(["Path", "Bytes"], rows)
    if info:
        lic = info.get("artworks", info).get("license_text") if isinstance(info.get("artworks", info), dict) else None
        if lic:
            w(f"`info.json`, artworks `license_text`: “{text(lic, 1000)}”")
            w()

    for t in ("artworks", "agents"):
        w(f"### 2.{2 if t == 'artworks' else 3} Fields: {t}")
        w()
        total = types[t]
        rows = [[f"`{k}`" + (" (CC BY 4.0, excluded)" if k in AIC_EXCLUDED else ""), pct(p, total), pct(f, total), ", ".join(x for x, _ in kinds.most_common())]
                for k, (p, f, kinds) in fields[t].items()]
        w(f"{len(rows)} fields over {total:,} records, in the order they first appear. Present: the key exists; filled: not null, empty string, empty list or empty object.")
        w()
        table(["Field", "Present", "Filled", "JSON types"], rows)

    w("### 2.4 Artwork fields for provenance, credit line and artist references")
    w()
    w("Fields whose name contains `provenance`, `credit` or `artist`; first 3 filled values in tarball order.")
    w()
    for k in [k for k in fields["artworks"] if k in samples]:
        w(f"**`{k}`**")
        w()
        for rid, v in samples[k]:
            w(f"- artwork {rid}: `{text(json.dumps(v, ensure_ascii=False), 300).replace('`', 'ʼ')}`")
        w()


def main():
    manifest = json.loads((RAW / "MANIFEST.json").read_text())
    w("# PROFILE: raw museum collection data")
    w()
    w("Generated by `make profile` (`ingest/profile.py`) from the files in `data/raw/`, fetched by `make fetch-data`. "
      "Facts only: counts, rates and samples. “Filled” means a non-empty value; a value of only spaces counts as filled.")
    w()
    profile_met(manifest)
    profile_aic(manifest)
    w("## References")
    w()
    w("- The Metropolitan Museum of Art, Open Access CSV: <https://github.com/metmuseum/openaccess>")
    w("- Art Institute of Chicago, public API data dump: <https://github.com/art-institute-of-chicago/api-data>")
    w("- Art Institute of Chicago API documentation: <https://api.artic.edu/docs>")
    w()
    OUT.write_text("\n".join(out))
    print(f"wrote {OUT} ({len(out)} lines)")


if __name__ == "__main__":
    main()
