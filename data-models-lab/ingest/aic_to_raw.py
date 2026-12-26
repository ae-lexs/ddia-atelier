"""Land the Art Institute of Chicago dump in Postgres as-is: one jsonb document per record.

Schema on read, at the edge: raw.aic_<entity> (doc jsonb, source_file text,
load_row bigint), one table per collection entity in ENTITIES. The archive is
streamed, never extracted to disk; load_row is the record's position in the
archive, per entity. Every table is dropped and reloaded on every run.

`description` is CC BY 4.0, not CC0, and is never loaded: every key named
`description`, at any depth, is removed before the document is written, and
the number removed is recorded. The `places` endpoint is CC BY 4.0 as a whole
(with Getty TGN data under ODC-By), per its own license_text, so it is not
loaded either (NOT_LOADED); artworks carry place_of_origin as text. The dump's website, shop and events endpoints
(articles, products, events, tours...) are not collection data and are skipped.

Record counts, the dump's date and its checksum go to data/raw/MANIFEST.json
under "artic-api-data.tar.bz2" -> "raw_load".
"""

import collections
import contextlib
import datetime
import hashlib
import json
import pathlib
import sys
import tarfile

import psycopg

DUMP = pathlib.Path("data/raw/artic-api-data.tar.bz2")
MANIFEST = pathlib.Path("data/raw/MANIFEST.json")
PREFIX = "artic-api-data/json/"
ENTITIES = ["artworks", "agents", "category-terms", "images", "galleries", "exhibitions",
            "agent-roles", "agent-types", "artwork-types", "artwork-date-qualifiers", "artwork-place-qualifiers"]
EXCLUDED = "description"
NOT_LOADED = {"places": "CC BY 4.0 as a whole, with Getty TGN data under ODC-By (its license_text); not CC0"}


def table(entity):
    return "aic_" + entity.replace("-", "_")


def strip(v, n):
    """Remove every key named EXCLUDED, at any depth; count removals in n."""
    if isinstance(v, dict):
        if EXCLUDED in v:
            del v[EXCLUDED]
            n[0] += 1
        for x in v.values():
            strip(x, n)
    elif isinstance(v, list):
        for x in v:
            strip(x, n)
    return v


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load():
    counts, removed, skipped, info, head = collections.Counter(), collections.Counter(), collections.Counter(), None, None
    with contextlib.ExitStack() as stack:
        conns, copies = {}, {}
        with psycopg.connect() as c:
            for e in NOT_LOADED:
                c.execute(f"DROP TABLE IF EXISTS raw.{table(e)}")
        for e in ENTITIES:
            c = stack.enter_context(psycopg.connect())
            c.execute(f"DROP TABLE IF EXISTS raw.{table(e)}")
            c.execute(f"CREATE TABLE raw.{table(e)} (load_row bigint PRIMARY KEY, source_file text NOT NULL, doc jsonb NOT NULL)")
            conns[e] = c
            copies[e] = stack.enter_context(c.cursor().copy(f"COPY raw.{table(e)} (load_row, source_file, doc) FROM STDIN"))
        with tarfile.open(DUMP, "r|bz2") as t:
            for m in t:
                if not m.isfile():
                    continue
                if m.name == PREFIX + "info.json":
                    info = json.load(t.extractfile(m))
                elif m.name == "artic-api-data/.git/logs/HEAD":
                    head = t.extractfile(m).read().decode().strip().splitlines()[-1]
                parts = m.name[len(PREFIX):].split("/") if m.name.startswith(PREFIX) else []
                if len(parts) == 2 and parts[0] in NOT_LOADED:
                    skipped[parts[0]] += 1
                if len(parts) != 2 or parts[0] not in copies or not parts[1].endswith(".json"):
                    continue
                e = parts[0]
                n = [0]
                doc = strip(json.load(t.extractfile(m)), n)
                removed[e] += n[0]
                counts[e] += 1
                copies[e].write_row((counts[e], m.name, json.dumps(doc, ensure_ascii=False)))
        # leaving the stack ends each COPY and commits each connection
    with psycopg.connect() as c:
        for e in ENTITIES:
            got = c.execute(f"SELECT count(*), count(*) FILTER (WHERE doc ? 'description') FROM raw.{table(e)}").fetchone()
            if got[0] != counts[e] or got[1]:
                sys.exit(f"raw.{table(e)}: {got[0]} rows for {counts[e]} records, {got[1]} with description")
            c.execute(f"ANALYZE raw.{table(e)}")
    return counts, removed, skipped, info, head


def main():
    counts, removed, skipped, info, head = load()
    m = json.loads(MANIFEST.read_text())
    entry = m["artic-api-data.tar.bz2"]
    digest = sha256(DUMP)
    if digest != entry["sha256"]:
        sys.exit(f"{DUMP}: sha256 {digest} differs from the manifest's {entry['sha256']}")
    commit_ts = int(head.split(">")[1].split()[0]) if head else None
    entry["raw_load"] = {
        "loaded_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "sha256_verified": digest,
        "dump_date_last_modified": entry["headers"]["Last-Modified"],
        "dump_git_commit_date": datetime.datetime.fromtimestamp(commit_ts, datetime.timezone.utc).isoformat() if commit_ts else None,
        "records": {table(e): counts[e] for e in ENTITIES},
        "description_keys_removed": {table(e): removed[e] for e in ENTITIES},
        "not_loaded": {e: {"records_in_dump": skipped[e], "reason": why} for e, why in NOT_LOADED.items()},
        "license_text": {e: (info or {}).get(e, {}).get("license_text") for e in [*ENTITIES, *NOT_LOADED]} if isinstance(info, dict) else None,
    }
    MANIFEST.write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n")
    for e in ENTITIES:
        print(f"raw.{table(e)}: {counts[e]:,} records, {removed[e]:,} description keys removed")
    for e, why in NOT_LOADED.items():
        print(f"not loaded: {e} ({skipped[e]:,} records): {why}")
    print(f"recorded in {MANIFEST}")


if __name__ == "__main__":
    main()
