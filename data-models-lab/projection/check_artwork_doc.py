"""Check core.artwork_doc against core.* itself, with no other store involved.

For a 1 % block sample of core.artwork_doc (about 5,000 works), plus the anchor
(45434) and the largest document (385517), the document is assembled again from
core.* and compared with the stored `doc`, field by field.

The second assembly is independent of the SQL build (core_to_artwork_doc.sql): it
is core_to_mongo.py's, which reads the link tables with one query, walks place
paths and splits titles in Python. Two implementations that agree on ~5,000
documents check both the build and its staleness (a copy that a write forgot).
Q1b itself returns a different shape (place paths as joined strings, no keys,
the raw artwork row), so it can't be compared with `doc` for equality.

The Mongo comparison is check_artwork_doc_vs_mongo.py (make check-artwork_doc-vs-mongo).
"""

import pathlib
import sys

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import core_to_mongo  # noqa: E402  (only its assembly; it connects to nothing on import)

TAIL = "FROM core.artwork a\nORDER BY a.artwork_id"
assert core_to_mongo.ARTWORKS_SQL.count(TAIL) == 1
SAMPLE_SQL = core_to_mongo.ARTWORKS_SQL.replace(TAIL, "FROM core.artwork a\nWHERE a.artwork_id = ANY(%s::uuid[])\nORDER BY a.artwork_id")

TABLE = sys.argv[1] if len(sys.argv) > 1 else "artwork_doc"   # artwork_doc_new: the shadow build, before the swap
assert TABLE in ("artwork_doc", "artwork_doc_new")

with psycopg.connect() as conn:
    n_doc, n_art = conn.execute(f"SELECT (SELECT count(*) FROM core.{TABLE}), (SELECT count(*) FROM core.artwork)").fetchone()
    if n_doc != n_art:
        raise SystemExit(f"core.{TABLE} has {n_doc} documents, core.artwork {n_art} rows")
    stored = dict(conn.execute(
        f"SELECT artwork_id::text, doc FROM core.{TABLE} TABLESAMPLE SYSTEM (1) "
        f"UNION SELECT d.artwork_id::text, d.doc FROM core.{TABLE} d JOIN core.artwork a USING (artwork_id) "
        "WHERE (a.source_id, a.source_object_id) IN (('met', '45434'), ('met', '385517'), ('aic', '111442'))").fetchall())
    paths = core_to_mongo.place_paths(conn)
    stats = {"titles_with_original": 0}
    rebuilt = {r[0]: core_to_mongo.artwork_doc(r, paths, stats)
               for r in conn.execute(SAMPLE_SQL, [list(stored)])}

diff = 0
for aid, doc in stored.items():
    again = rebuilt.get(aid)
    if again != doc:
        diff += 1
        if diff <= 3:
            keys = sorted(set(doc) | set(again or {}))
            print("DIFF", aid, [k for k in keys if (again or {}).get(k) != doc.get(k)])
if diff:
    raise SystemExit(f"{diff} of {len(stored)} documents differ from core.*")
print(f"core.{TABLE}: {n_doc} documents; compared {len(stored)} with core.*, 0 differ")
