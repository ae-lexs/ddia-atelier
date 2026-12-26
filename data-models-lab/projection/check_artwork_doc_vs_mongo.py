"""Optional: check that core.artwork_doc holds the same documents as Mongo's `artworks`.

Compares a 1 % block sample plus the anchor (45434) and the largest document
(385517), field by field. Run after `make project-artwork_doc` and `make project-mongo`.
"""

import os, psycopg
from pymongo import MongoClient
db = MongoClient(os.environ["MONGO_URI"]).museum
with psycopg.connect() as c:
    rows = c.execute("SELECT artwork_id::text, doc FROM core.artwork_doc TABLESAMPLE SYSTEM (1) "
                     "UNION ALL SELECT d.artwork_id::text, d.doc FROM core.artwork_doc d JOIN core.artwork a USING (artwork_id) "
                     "WHERE a.source_object_id IN ('45434', '385517')").fetchall()
diff = 0
for aid, doc in rows:
    m = db.artworks.find_one({"_id": aid})
    if m != doc:
        diff += 1
        if diff <= 3:
            print("DIFF", aid, sorted(k for k in set(m) | set(doc) if m.get(k) != doc.get(k)))
if diff:
    raise SystemExit(f"{diff} documents differ")
print(f"compared {len(rows)} documents, {diff} differ; mongo count {db.artworks.estimated_document_count()}")
