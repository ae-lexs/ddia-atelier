"""Project core.* (Postgres) into MongoDB: artworks, constituents, parties.

The document store is a derived projection of the relational one: identity,
anonymous flags, parsed parties and places come from core.*, never from the
CSV. Rerunnable: the three collections are dropped and rebuilt, then indexed.

Choices where docs/briefs/BRIEF-03-mongo.md leaves room (listed in reports/PROJECTION-mongo.md):
  * ids (_id and every *key) are the Postgres UUIDs as strings;
  * `terms` carries every artwork_term row (subject and classification);
    `classification` is the labels of the classification rows;
  * `dynasty` and `reign` are included because Q1 reads them (to_jsonb(a));
  * places: `path` and `keys` run from the linked (deepest) place up to the root.
"""

import json
import os
import pathlib
import time

import psycopg
from pymongo import ASCENDING, MongoClient

DB = "museum"
BATCH = 5000
STATS = pathlib.Path("logs/project-mongo.json")

ARTWORKS_SQL = """
SELECT a.artwork_id::text, a.source_id, a.source_object_id, a.accession_number, a.title_display, a.title_original, a.object_name,
       a.department, a.medium_display, a.dimensions_display, a.date_display, a.begin_year, a.end_year,
       a.culture, a.period, a.dynasty, a.reign, a.credit_line, a.accession_year, a.is_public_domain, a.extra,
  (SELECT coalesce(jsonb_agg(jsonb_build_object(
            'key', c.constituent_id, 'name', c.display_name, 'role', ac.role, 'qualifier', ac.attribution_qualifier,
            'nationality', c.nationality, 'born', c.birth_year, 'died', c.death_year,
            'identity_basis', c.identity_basis, 'is_anonymous', c.is_anonymous, 'order', ac.display_order)
          ORDER BY ac.display_order, c.display_name, ac.role), '[]')
     FROM core.artwork_constituent ac JOIN core.constituent c USING (constituent_id)
    WHERE ac.artwork_id = a.artwork_id),
  (SELECT coalesce(jsonb_agg(jsonb_build_object(
            'seq', aq.seq, 'party_key', p.party_id, 'party', p.name, 'party_kind', p.party_kind,
            'mode', aq.mode, 'year', aq.year) ORDER BY aq.seq), '[]')
     FROM core.artwork_acquisition aq JOIN core.party p USING (party_id)
    WHERE aq.artwork_id = a.artwork_id),
  (SELECT coalesce(jsonb_agg(jsonb_build_object('relation', ap.relation, 'place', ap.place_id)
          ORDER BY ap.relation, ap.place_id), '[]')
     FROM core.artwork_place ap WHERE ap.artwork_id = a.artwork_id),
  (SELECT coalesce(jsonb_agg(jsonb_build_object('key', t.term_id, 'label', t.label, 'kind', at.term_kind, 'aat', t.aat_uri)
          ORDER BY at.term_kind, t.label), '[]')
     FROM core.artwork_term at JOIN core.term t USING (term_id) WHERE at.artwork_id = a.artwork_id),
  (SELECT coalesce(jsonb_agg(jsonb_build_object('seq', pe.seq, 'owner_text', pe.owner_text, 'start_year', pe.start_year,
            'end_year', pe.end_year, 'party_key', pe.party_id) ORDER BY pe.seq), '[]')
     FROM core.provenance_event pe WHERE pe.artwork_id = a.artwork_id)
FROM core.artwork a
ORDER BY a.artwork_id
"""


def place_paths(conn):
    """place_id -> (names, keys), from the place up to its root."""
    parent = {}
    for pid, name, par in conn.execute("SELECT place_id::text, name, parent_place_id::text FROM core.place"):
        parent[pid] = (name, par)
    paths = {}
    for pid in parent:
        names, keys, cur = [], [], pid
        while cur:
            names.append(parent[cur][0])
            keys.append(cur)
            cur = parent[cur][1]
        paths[pid] = (names, keys)
    return paths


def artwork_doc(r, paths, stats):
    (aid, src, oid, acc, title, original, obj_name, dept, medium, dims, date_display, begin, end, culture, period, dynasty, reign,
     credit, acc_year, pd, extra, constituents, acquisition, places, terms, provenance) = r
    english = title if original is not None else None   # migration 004 (D5): core holds the split
    stats["titles_with_original"] += original is not None
    doc = {
        "_id": aid,
        "source": {"id": src, "object_id": oid, "accession_number": acc},
        "title": {"display": title, "original": original, "english": english},
        "object_name": obj_name,
        "classification": [t["label"] for t in terms if t["kind"] == "classification"],
        "department": dept, "medium": medium, "dimensions": dims,
        "date": {"display": date_display, "begin": begin, "end": end},
        "culture": culture, "period": period, "dynasty": dynasty, "reign": reign,
        "credit_line": credit, "accession_year": acc_year, "is_public_domain": pd,
        "constituents": constituents,
        "acquisition": acquisition,
        "places": [{"relation": p["relation"], "path": paths[p["place"]][0], "keys": paths[p["place"]][1]} for p in places],
        "terms": terms,
        "provenance": provenance,   # D7: the ordered chain, embedded
    }
    clash = set(extra or {}) & set(doc)   # D6: extra fields are plain fields; one may not replace a modelled one
    if clash:
        raise SystemExit(f"artwork {aid}: extra fields clash with the document: {sorted(clash)}")
    return doc | (extra or {})


def main():
    t0 = time.monotonic()
    stats = {"titles_with_original": 0}
    mongo = MongoClient(os.environ["MONGO_URI"])
    db = mongo[DB]
    for c in ("artworks", "constituents", "parties"):
        db.drop_collection(c)
    with psycopg.connect() as conn:
        paths = place_paths(conn)
        db.constituents.insert_many(
            [{"_id": cid, "display_name": n, "alpha_sort": a, "nationality": nat, "birth_year": b, "death_year": d,
              "bio_display": bio, "gender": g, "ulan_uri": u, "wikidata_uri": w, "identity_basis": basis, "is_anonymous": anon}
             for cid, n, a, nat, b, d, bio, g, u, w, basis, anon in conn.execute(
                "SELECT constituent_id::text, display_name, alpha_sort, nationality, birth_year, death_year, bio_display, "
                "gender, ulan_uri, wikidata_uri, identity_basis, is_anonymous FROM core.constituent")], ordered=False)
        db.parties.insert_many(
            [{"_id": pid, "name": n, "party_kind": k, "constituent_key": c}
             for pid, n, k, c in conn.execute("SELECT party_id::text, name, party_kind, constituent_id::text FROM core.party")],
            ordered=False)
        batch = []
        with conn.cursor(name="artworks") as cur:
            cur.itersize = BATCH
            cur.execute(ARTWORKS_SQL)
            for r in cur:
                batch.append(artwork_doc(r, paths, stats))
                if len(batch) == BATCH:
                    db.artworks.insert_many(batch, ordered=False)
                    batch = []
        if batch:
            db.artworks.insert_many(batch, ordered=False)
    t_load = time.monotonic()
    db.artworks.create_index([("source.id", ASCENDING), ("source.object_id", ASCENDING)], unique=True)
    for field in ("constituents.key", "acquisition.party_key", "period", "date.begin"):
        db.artworks.create_index([(field, ASCENDING)])
    t_idx = time.monotonic()
    stats |= {
        "artworks": db.artworks.estimated_document_count(),
        "constituents": db.constituents.estimated_document_count(),
        "parties": db.parties.estimated_document_count(),
        "load_s": round(t_load - t0, 1), "index_s": round(t_idx - t_load, 1),
    }
    STATS.parent.mkdir(exist_ok=True)
    STATS.write_text(json.dumps(stats, indent=1) + "\n")
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
