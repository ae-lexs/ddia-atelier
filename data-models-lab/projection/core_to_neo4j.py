"""Project core.* (Postgres) into Neo4j, following docs/GRAPH-DESIGN.md.

Two steps, both run by projection/core_to_neo4j.sh:
  export  core.* -> data/neo4j-import/*.csv, with neo4j-admin import headers
          (the bulk importer then builds the store offline, into an empty database);
  finish  after the import: constraints and indexes, then the counts the brief
          expects, compared with core.* (exits 1 on a mismatch), into logs/project-neo4j.json.

Properties are the ones in the design's diagram. A NULL in core.* becomes an
absent property: Neo4j does not store nulls. `:Anonymous` is set at import,
from core.constituent.is_anonymous, because the diagram has no is_anonymous
property to set it from afterwards.
"""

import json
import os
import pathlib
import re
import sys
import time

import psycopg
from neo4j import GraphDatabase

OUT = pathlib.Path("data/neo4j-import")
STATS = pathlib.Path("logs/project-neo4j.json")

# file -> (header, SELECT); header names follow the neo4j-admin import format
EXPORTS = {
    "artworks.csv": (
        "artwork_id:ID(Artwork),source_id,source_object_id,title_display,title_original,date_display,"
        "begin_year:int,end_year:int,classification,culture,period,department,credit_line,:LABEL",
        """SELECT artwork_id, source_id, source_object_id, title_display, title_original,
                  date_display, begin_year, end_year, classification, culture, period, department, credit_line,
                  'Artwork'
           FROM core.artwork"""),
    "constituents.csv": (
        "constituent_id:ID(Constituent),display_name,nationality,birth_year:int,death_year:int,identity_basis,ulan_uri,:LABEL",
        """SELECT constituent_id, display_name, nationality, birth_year, death_year, identity_basis, ulan_uri,
                  CASE WHEN is_anonymous THEN 'Constituent;Anonymous' ELSE 'Constituent' END
           FROM core.constituent"""),
    "parties.csv": ("party_id:ID(Party),name,party_kind,:LABEL",
                    "SELECT party_id, name, party_kind, 'Party' FROM core.party"),
    "places.csv": ("place_id:ID(Place),name,place_type,:LABEL",
                   "SELECT place_id, name, place_type, 'Place' FROM core.place"),
    "terms.csv": ("term_id:ID(Term),label,aat_uri,:LABEL",
                  "SELECT term_id, label, aat_uri, 'Term' FROM core.term"),
    "made_by.csv": (":START_ID(Artwork),:END_ID(Constituent),role,qualifier,order:int,:TYPE",
                    "SELECT artwork_id, constituent_id, role, attribution_qualifier, display_order, 'MADE_BY' "
                    "FROM core.artwork_constituent"),
    "acquired_from.csv": (":START_ID(Artwork),:END_ID(Party),seq:int,mode,year:int,:TYPE",
                          "SELECT artwork_id, party_id, seq, mode, year, 'ACQUIRED_FROM' FROM core.artwork_acquisition"),
    "located.csv": (":START_ID(Artwork),:END_ID(Place),relation,:TYPE",
                    "SELECT artwork_id, place_id, relation, 'LOCATED' FROM core.artwork_place"),
    "within.csv": (":START_ID(Place),:END_ID(Place),:TYPE",
                   "SELECT place_id, parent_place_id, 'WITHIN' FROM core.place WHERE parent_place_id IS NOT NULL"),
    "tagged.csv": (":START_ID(Artwork),:END_ID(Term),kind,:TYPE",
                   "SELECT artwork_id, term_id, term_kind, 'TAGGED' FROM core.artwork_term"),
    # D7: an ownership event is a node, so Q5 can walk the chain. event_id is the import key.
    "ownership_events.csv": ("event_id:ID(OwnershipEvent),seq:int,owner_text,start_year:int,end_year:int,:LABEL",
                             "SELECT artwork_id::text || ':' || seq, seq, owner_text, start_year, end_year, 'OwnershipEvent' "
                             "FROM core.provenance_event"),
    "of.csv": (":START_ID(OwnershipEvent),:END_ID(Artwork),:TYPE",
               "SELECT artwork_id::text || ':' || seq, artwork_id, 'OF' FROM core.provenance_event"),
    "by.csv": (":START_ID(OwnershipEvent),:END_ID(Party),:TYPE",
               "SELECT artwork_id::text || ':' || seq, party_id, 'BY' FROM core.provenance_event WHERE party_id IS NOT NULL"),
    "next.csv": (":START_ID(OwnershipEvent),:END_ID(OwnershipEvent),:TYPE",
                 "SELECT p.artwork_id::text || ':' || p.seq, n.artwork_id::text || ':' || n.seq, 'NEXT' "
                 "FROM core.provenance_event p JOIN core.provenance_event n ON n.artwork_id = p.artwork_id AND n.seq = p.seq + 1"),
}

SCHEMA = [
    "CREATE CONSTRAINT artwork_id IF NOT EXISTS FOR (n:Artwork) REQUIRE n.artwork_id IS UNIQUE",
    "CREATE CONSTRAINT constituent_id IF NOT EXISTS FOR (n:Constituent) REQUIRE n.constituent_id IS UNIQUE",
    "CREATE CONSTRAINT party_id IF NOT EXISTS FOR (n:Party) REQUIRE n.party_id IS UNIQUE",
    "CREATE CONSTRAINT place_id IF NOT EXISTS FOR (n:Place) REQUIRE n.place_id IS UNIQUE",
    "CREATE CONSTRAINT term_id IF NOT EXISTS FOR (n:Term) REQUIRE n.term_id IS UNIQUE",
    "CREATE CONSTRAINT event_id IF NOT EXISTS FOR (n:OwnershipEvent) REQUIRE n.event_id IS UNIQUE",
    "CREATE INDEX artwork_source IF NOT EXISTS FOR (n:Artwork) ON (n.source_id, n.source_object_id)",
    "CREATE INDEX artwork_period IF NOT EXISTS FOR (n:Artwork) ON (n.period)",
    "CREATE INDEX artwork_begin_year IF NOT EXISTS FOR (n:Artwork) ON (n.begin_year)",
    "CREATE INDEX party_kind IF NOT EXISTS FOR (n:Party) ON (n.party_kind)",
    # Fairness fix: Postgres finds a party by name through UNIQUE (name, party_kind);
    # without this index c6 scans every :Party node to find one.
    "CREATE INDEX party_name IF NOT EXISTS FOR (n:Party) ON (n.name)",
]

# label or relationship type -> (Cypher count, core.* count)
COUNTS = {
    ":Artwork": ("MATCH (n:Artwork) RETURN count(n)", "SELECT count(*) FROM core.artwork"),
    ":Constituent": ("MATCH (n:Constituent) RETURN count(n)", "SELECT count(*) FROM core.constituent"),
    ":Anonymous": ("MATCH (n:Anonymous) RETURN count(n)", "SELECT count(*) FROM core.constituent WHERE is_anonymous"),
    ":Party": ("MATCH (n:Party) RETURN count(n)", "SELECT count(*) FROM core.party"),
    ":Place": ("MATCH (n:Place) RETURN count(n)", "SELECT count(*) FROM core.place"),
    ":Term": ("MATCH (n:Term) RETURN count(n)", "SELECT count(*) FROM core.term"),
    "MADE_BY": ("MATCH ()-[r:MADE_BY]->() RETURN count(r)", "SELECT count(*) FROM core.artwork_constituent"),
    "ACQUIRED_FROM": ("MATCH ()-[r:ACQUIRED_FROM]->() RETURN count(r)", "SELECT count(*) FROM core.artwork_acquisition"),
    "LOCATED": ("MATCH ()-[r:LOCATED]->() RETURN count(r)", "SELECT count(*) FROM core.artwork_place"),
    "TAGGED": ("MATCH ()-[r:TAGGED]->() RETURN count(r)", "SELECT count(*) FROM core.artwork_term"),
    "WITHIN": ("MATCH ()-[r:WITHIN]->() RETURN count(r)", "SELECT count(*) FROM core.place WHERE parent_place_id IS NOT NULL"),
    ":OwnershipEvent": ("MATCH (n:OwnershipEvent) RETURN count(n)", "SELECT count(*) FROM core.provenance_event"),
    "OF": ("MATCH ()-[r:OF]->() RETURN count(r)", "SELECT count(*) FROM core.provenance_event"),
    "BY": ("MATCH ()-[r:BY]->() RETURN count(r)", "SELECT count(*) FROM core.provenance_event WHERE party_id IS NOT NULL"),
    "NEXT": ("MATCH ()-[r:NEXT]->() RETURN count(r)",
             "SELECT count(*) FROM core.provenance_event p JOIN core.provenance_event n ON n.artwork_id = p.artwork_id AND n.seq = p.seq + 1"),
}
# the brief's expected numbers (WITHIN: "places with a parent", taken from core.place)
EXPECTED = {":Artwork": 504013, ":Constituent": 63076, ":Anonymous": 245, ":Party": 17932, ":Place": 7491,
            ":Term": 1910, "MADE_BY": 479648, "ACQUIRED_FROM": 551308, "LOCATED": 98387, "TAGGED": 911962}


def with_extra(conn, header, sql):
    """D6: every key of artwork.extra becomes an Artwork property. The importer's header must
    name each one, and a property holds only scalars or lists of scalars, so every value is
    exported as text (a nested value as its JSON)."""
    keys = [k for (k,) in conn.execute("SELECT DISTINCT jsonb_object_keys(extra) FROM core.artwork WHERE extra IS NOT NULL ORDER BY 1")]
    bad = [k for k in keys if not re.fullmatch(r"[a-z][a-z0-9_]*", k)]
    clash = set(keys) & {h.split(":")[0] for h in header.split(",")}
    if bad or clash:
        sys.exit(f"artwork.extra keys unusable as properties: {bad or sorted(clash)}")
    cols = "".join(f", a.extra ->> '{k}'" for k in keys)
    return header + "".join(f",{k}" for k in keys), f"SELECT x.*{cols} FROM ({sql}) x JOIN core.artwork a USING (artwork_id)"


def export():
    t0 = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {}
    with psycopg.connect() as conn:
        for name, (header, sql) in EXPORTS.items():
            if name == "artworks.csv":
                header, sql = with_extra(conn, header, sql)
            with open(OUT / name, "wb") as f:
                f.write((header + "\n").encode())
                with conn.cursor().copy(f"COPY ({sql}) TO STDOUT WITH (FORMAT csv)") as cp:
                    for chunk in cp:
                        f.write(chunk)
            rows[name] = conn.execute(f"SELECT count(*) FROM ({sql}) s").fetchone()[0]
    stats = {"export_s": round(time.monotonic() - t0, 1), "exported_rows": rows}
    STATS.parent.mkdir(exist_ok=True)
    STATS.write_text(json.dumps(stats, indent=1) + "\n")
    print(json.dumps(stats))


def finish(import_s):
    stats = json.loads(STATS.read_text())
    stats["import_s"] = float(import_s)
    driver = GraphDatabase.driver(os.environ["NEO4J_URI"], auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
    t0 = time.monotonic()
    with driver.session() as s:
        for stmt in SCHEMA:
            s.run(stmt).consume()
        s.run("CALL db.awaitIndexes(600)").consume()
        stats["schema_s"] = round(time.monotonic() - t0, 1)
        got = {k: s.run(c).single()[0] for k, (c, _) in COUNTS.items()}
        stats["constraints"] = [r["name"] for r in s.run("SHOW CONSTRAINTS YIELD name RETURN name ORDER BY name")]
        stats["indexes"] = [r["name"] for r in s.run("SHOW INDEXES YIELD name, type WHERE type <> 'LOOKUP' RETURN name ORDER BY name")]
    driver.close()
    with psycopg.connect() as conn:
        core = {k: conn.execute(q).fetchone()[0] for k, (_, q) in COUNTS.items()}
    checks = {k: {"neo4j": got[k], "core": core[k], "expected": EXPECTED.get(k, core[k])} for k in COUNTS}
    stats["counts"] = checks
    STATS.write_text(json.dumps(stats, indent=1) + "\n")
    bad = {k: v for k, v in checks.items() if not (v["neo4j"] == v["core"] == v["expected"])}
    print(json.dumps({k: v["neo4j"] for k, v in checks.items()}))
    if bad:
        print(f"COUNT MISMATCH: {json.dumps(bad)}")
        sys.exit(1)


if __name__ == "__main__":
    {"export": lambda: export(), "finish": lambda: finish(sys.argv[2])}[sys.argv[1]]()
