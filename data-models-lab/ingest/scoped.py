"""Scoped reload of one source in core.*, shared by every <source>_to_core.py.

delete_source() removes one source's artworks and their link rows, then the
shared entities (constituents, parties, places, terms) that nothing references
any more, in dependency order, in one transaction. A shared entity still used
by another source's artwork, by a party (party.constituent_id) or by another
source's crosswalk row (constituent_source_id), stays.

copy() loads per-source rows. copy_shared() loads shared entities through a
temporary table with ON CONFLICT DO NOTHING: an entity another source already
holds keeps its existing row (IDs are uuid5 of the identity key, so the same
entity gets the same ID from any source).
"""

import psycopg

LINKS = ["provenance_event", "artwork_acquisition", "artwork_term", "artwork_place", "artwork_constituent"]
ORPHANS = [  # (table, statement), children before parents: parties reference constituents
    ("party", """DELETE FROM core.party p
                 WHERE NOT EXISTS (SELECT 1 FROM core.artwork_acquisition x WHERE x.party_id = p.party_id)
                   AND NOT EXISTS (SELECT 1 FROM core.provenance_event x WHERE x.party_id = p.party_id)"""),
    ("constituent", """DELETE FROM core.constituent c
                       WHERE NOT EXISTS (SELECT 1 FROM core.artwork_constituent x WHERE x.constituent_id = c.constituent_id)
                         AND NOT EXISTS (SELECT 1 FROM core.party x WHERE x.constituent_id = c.constituent_id)
                         AND NOT EXISTS (SELECT 1 FROM core.constituent_source_id x WHERE x.constituent_id = c.constituent_id)"""),
    ("term", """DELETE FROM core.term t
                WHERE NOT EXISTS (SELECT 1 FROM core.artwork_term x WHERE x.term_id = t.term_id)"""),
    ("place", """WITH RECURSIVE used AS (    -- places linked to an artwork, and all their ancestors
                     SELECT DISTINCT place_id FROM core.artwork_place
                     UNION
                     SELECT p.parent_place_id FROM core.place p JOIN used u ON u.place_id = p.place_id
                     WHERE p.parent_place_id IS NOT NULL)
                 DELETE FROM core.place WHERE place_id NOT IN (SELECT place_id FROM used)"""),
]
TABLES = ["artwork", *LINKS, "constituent", "constituent_source_id", "party", "place", "term"]


def delete_source(conn, source_id):
    """Delete one source's rows; return the rows deleted per table."""
    n = {}
    with conn.transaction():
        for t in LINKS:
            n[t] = conn.execute(f"DELETE FROM core.{t} x USING core.artwork a "
                                f"WHERE a.artwork_id = x.artwork_id AND a.source_id = %s", [source_id]).rowcount
        n["constituent_source_id"] = conn.execute("DELETE FROM core.constituent_source_id WHERE source_id = %s",
                                                  [source_id]).rowcount
        n["artwork"] = conn.execute("DELETE FROM core.artwork WHERE source_id = %s", [source_id]).rowcount
        for t, sql in ORPHANS:
            n[t] = conn.execute(sql).rowcount
    return n


def copy(cur, table, cols, rows):
    with cur.copy(f"COPY core.{table} ({', '.join(cols)}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)


def copy_shared(cur, table, cols, rows):
    cur.execute(f"CREATE TEMP TABLE stage_{table} (LIKE core.{table}) ON COMMIT DROP")
    with cur.copy(f"COPY stage_{table} ({', '.join(cols)}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)
    c = ", ".join(cols)
    cur.execute(f"INSERT INTO core.{table} ({c}) SELECT {c} FROM stage_{table} ON CONFLICT DO NOTHING")


def vacuum():
    """The delete leaves dead rows; reclaim them and refresh the planner's statistics."""
    with psycopg.connect(autocommit=True) as conn:
        for t in TABLES:
            conn.execute(f"VACUUM (ANALYZE) core.{t}")
