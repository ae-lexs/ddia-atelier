"""Ingest: raw.aic_* -> core.* (Chicago only), then write reports/INGEST-aic.md.

The decisions of brief 05b, applied as written:
  D1  place_of_origin -> core.place (place_type 'origin_text', no parent), linked
      'Made in'. Not merged into the Met's hierarchy.
  D2  an agent merges into an existing constituent only when name, birth year and
      death year all equal those of exactly one constituent (match_basis
      'name_dates'); otherwise it becomes a constituent of its own
      (identity_basis 'source_key'). Every agent gets a crosswalk row.
  D4  terms by normalized label (the Met's key), kinds classification, subject,
      style, material, technique.
  D5  title -> title_display; title_original stays NULL.
  D6  every field mapped below goes to a column or table; every other filled
      field goes to artwork.extra.
  D7  provenance_text -> provenance_event (ingest/provenance.py), parties resolved
      after this source's own parties are loaded.
Credit lines use the shared parser (ingest/credit_line.py, D3). Rerunnable and scoped by
source (ingest/scoped.py). Rows the schema can't take are skipped and counted.
"""

import collections
import pathlib
import sys
import time

import psycopg
from psycopg.types.json import Jsonb

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import aic_to_raw  # noqa: E402
import provenance  # noqa: E402
import scoped  # noqa: E402
from credit_line import VERSION as PARSER, parse as parse_credit  # noqa: E402
from met_to_core import ANON, clean, norm, uid  # noqa: E402

OUT = pathlib.Path("reports/INGEST-aic.md")
SRC = "aic"
KINDS = [("classification", "classification_titles"), ("subject", "subject_titles"), ("style", "style_titles"),
         ("material", "material_titles"), ("technique", "technique_titles")]
MAPPED = {"id", "main_reference_number", "title", "artwork_type_title", "classification_title", "department_title",
          "medium_display", "dimensions", "date_display", "date_start", "date_end", "credit_line", "is_public_domain",
          "place_of_origin", "artist_ids", "provenance_text", *(t for _, t in KINDS)}
EMPTY = (None, "", [], {})


def text(v):
    """Stored text, trimmed only, as the Met's clean(); norm() is for identity keys."""
    return clean(v) if isinstance(v, str) else None


def key(v):
    return (norm(v) or None) if isinstance(v, str) else None


def integer(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def agents(conn, n):
    """Chicago agent id -> constituent id, the new constituents and the crosswalk rows (D2)."""
    met = collections.defaultdict(set)
    for cid, name, b, d in conn.execute("SELECT constituent_id::text, display_name, birth_year, death_year FROM core.constituent "
                                        "WHERE birth_year IS NOT NULL AND death_year IS NOT NULL"):
        met[(norm(name), b, d)].add(cid)
    to_cid, new, walk = {}, [], []
    for (doc,) in conn.execute("SELECT doc FROM raw.aic_agents ORDER BY load_row"):
        gid, name = str(doc["id"]), text(doc.get("title"))
        b, d = integer(doc.get("birth_date")), integer(doc.get("death_date"))
        if b is not None and d is not None and b > d:
            n["agents: birth > death, years loaded as NULL"] += 1
            b = d = None
        found = met.get((key(name), b, d), set()) if name and b is not None and d is not None else set()
        if len(found) == 1:
            cid = next(iter(found))
            n["agents merged into an existing constituent (name_dates)"] += 1
            walk.append((cid, SRC, gid, "name_dates"))
        else:
            if len(found) > 1:
                n["agents with more than one candidate: not merged (ambiguous)"] += 1
            cid = str(uid("constituent", "source_key", SRC, gid))
            ulan = integer(doc.get("ulan_id"))
            new.append((cid, name or f"(agent {gid})", text(doc.get("sort_title")), b, d,
                        f"http://vocab.getty.edu/page/ulan/{ulan}" if ulan else None,
                        "source_key", bool(name and ANON.match(name))))
            n["agents loaded as new constituents (source_key)"] += 1
            walk.append((cid, SRC, gid, "source_key"))
        to_cid[gid] = cid
    return to_cid, new, walk


def transform(conn, to_cid, n, unmatched):
    art, ac, places, ap, terms, at, parties, acq, prov_raw = [], {}, {}, {}, {}, {}, {}, [], []
    with conn.cursor(name="aic") as cur:
        cur.itersize = 5000
        cur.execute("SELECT doc FROM raw.aic_artworks ORDER BY load_row")
        for (doc,) in cur:
            oid = str(doc["id"])
            aid = uid("artwork", SRC, oid)
            b, e = integer(doc.get("date_start")), integer(doc.get("date_end"))
            if b is not None and e is not None and b > e:
                n["artworks: date_start > date_end, years loaded as NULL"] += 1
                b = e = None
            extra = {k: v for k, v in doc.items() if k not in MAPPED and v not in EMPTY}
            line = text(doc.get("credit_line"))
            art.append((aid, SRC, oid, text(doc.get("main_reference_number")), text(doc.get("title")), None,
                        text(doc.get("artwork_type_title")), text(doc.get("classification_title")),
                        text(doc.get("department_title")), text(doc.get("medium_display")), text(doc.get("dimensions")),
                        text(doc.get("date_display")), b, e, line,
                        doc.get("is_public_domain") if isinstance(doc.get("is_public_domain"), bool) else None,
                        Jsonb(extra) if extra else None))
            for order, gid in enumerate(dict.fromkeys(doc.get("artist_ids") or []), 1):
                cid = to_cid.get(str(gid))
                if cid is None:
                    n["artist ids with no agent record: link skipped"] += 1
                    continue
                ac[(aid, cid, "Artist")] = (None, None, order)
            origin = text(doc.get("place_of_origin"))
            if origin:
                pid = uid("place", "origin_text", origin)
                places[pid] = origin
                ap[(aid, pid, "Made in")] = None
            for kind, field in KINDS:
                for label in doc.get(field) or []:
                    k = key(label)   # the Met's term identity: the normalized label
                    if k:
                        terms.setdefault(k, set()).add(kind)
                        at[(aid, uid("term", k), kind)] = None
            if line:
                found, um, _, y = parse_credit(line)
                unmatched.update(um)
                n["credit lines with no party parsed"] += not found
                for seq, (mode, kind, name) in enumerate(found, 1):
                    pid = uid("party", kind, name)
                    parties.setdefault(pid, (name, kind))
                    acq.append((aid, seq, pid, mode, y, PARSER))
            if text(doc.get("provenance_text")):
                prov_raw.append((aid, oid, doc["provenance_text"]))
    return art, ac, places, ap, terms, at, parties, acq, prov_raw


def land_raw_if_missing():
    """Land the dump when any raw.aic_* table is missing, as met_to_core.py does for the Met."""
    with psycopg.connect() as conn:
        missing = [t for t in map(aic_to_raw.table, aic_to_raw.ENTITIES)
                   if not conn.execute("SELECT to_regclass(%s)", (f"raw.{t}",)).fetchone()[0]]
    if missing:
        print(f"raw.{missing[0]} missing ({len(missing)} of {len(aic_to_raw.ENTITIES)} raw tables): loading them first", flush=True)
        aic_to_raw.main()   # also checks the dump's sha256 and records the load in the manifest


def main():
    land_raw_if_missing()   # before anything in core.* is deleted
    t0 = time.monotonic()
    n, unmatched = collections.Counter(), collections.Counter()
    with psycopg.connect() as conn:
        deleted = scoped.delete_source(conn, SRC)
    t_delete = time.monotonic()
    with psycopg.connect() as conn:
        to_cid, new_cons, walk = agents(conn, n)
        art, ac, places, ap, terms, at, parties, acq, prov_raw = transform(conn, to_cid, n, unmatched)
    t_read = time.monotonic()
    copy, shared = scoped.copy, scoped.copy_shared
    with psycopg.connect() as conn, conn.cursor() as cur:
        cur.execute("INSERT INTO core.source VALUES ('aic', 'Art Institute of Chicago', 'CC0 (description, CC BY 4.0, not loaded)') "
                    "ON CONFLICT (source_id) DO UPDATE SET name = EXCLUDED.name, license = EXCLUDED.license")
        copy(cur, "artwork", ["artwork_id", "source_id", "source_object_id", "accession_number", "title_display", "title_original",
                              "object_name", "classification", "department", "medium_display", "dimensions_display", "date_display",
                              "begin_year", "end_year", "credit_line", "is_public_domain", "extra"], art)
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "constituent", ["constituent_id", "display_name", "alpha_sort", "birth_year", "death_year", "ulan_uri",
                                    "identity_basis", "is_anonymous"], new_cons)
        copy(cur, "constituent_source_id", ["constituent_id", "source_id", "source_constituent_id", "match_basis"], walk)
        copy(cur, "artwork_constituent", ["artwork_id", "constituent_id", "role", "attribution_qualifier", "role_suffix",
                                          "display_order"], (k + v for k, v in ac.items()))
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "place", ["place_id", "name", "place_type"], ((k, v, "origin_text") for k, v in places.items()))
        copy(cur, "artwork_place", ["artwork_id", "place_id", "relation"], ap.keys())
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "term", ["term_id", "label"], ((uid("term", k), k) for k in terms))
        copy(cur, "artwork_term", ["artwork_id", "term_id", "term_kind"], at.keys())
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "party", ["party_id", "name", "party_kind"], ((k, *v) for k, v in parties.items()))
        copy(cur, "artwork_acquisition", ["artwork_id", "seq", "party_id", "mode", "year", "parser_version"], acq)
    with psycopg.connect() as conn, conn.cursor() as cur:   # parties of every source exist now
        resolve = provenance.resolver(conn)
        prov, samples = [], []
        for aid, oid, t in prov_raw:
            ev = provenance.events(t)
            prov += [(aid, seq, resolve(name) if name else None, owner, y0, y1) for seq, owner, y0, y1, name in ev]
            if len(samples) < 10 and len(ev) > 1:
                samples.append((oid, t, ev))
        copy(cur, "provenance_event", ["artwork_id", "seq", "party_id", "owner_text", "start_year", "end_year"], prov)
    scoped.vacuum()
    t_load = time.monotonic()
    with psycopg.connect() as conn:
        report(conn, n, unmatched, prov_raw, prov, samples, terms, deleted,
               {"scoped_delete_s": t_delete - t0, "read_transform_s": t_read - t_delete, "load_s": t_load - t_read,
                "total_s": t_load - t0})
    print(f"ingest done in {t_load - t0:.1f} s; wrote {OUT}")


def report(conn, n, unmatched, prov_raw, prov, samples, terms, deleted, times):
    one = lambda sql, *a: conn.execute(sql, a or None).fetchone()[0]  # noqa: E731
    q = lambda sql, *a: conn.execute(sql, a or None).fetchall()  # noqa: E731
    out = []
    w = out.append

    def table(h, rows):
        w("| " + " | ".join(h) + " |")
        w("|" + "|".join("---" for _ in h) + "|")
        for r in rows:
            w("| " + " | ".join(f"{x:,}" if isinstance(x, int) else str(x).replace("|", "\\|") for x in r) + " |")
        w("")

    pct = lambda a, b: f"{100 * a / b:.2f}%" if b else "n/a"  # noqa: E731
    n_art = one("SELECT count(*) FROM core.artwork WHERE source_id = 'aic'")
    w("# INGEST: Art Institute of Chicago → core")
    w("")
    w("Generated by `make ingest-aic` (`ingest/aic_to_core.py`) from `raw.aic_*` (`make ingest-aic-raw`), after the Met "
      "(`make ingest-met`). The decisions applied are brief 05b's D1–D7 (`docs/briefs/BRIEF-05b-aic-decisions.md`). "
      f"Credit lines: parser `{PARSER}`. Counts are Chicago's rows only.")
    w("")
    w("## 1. Rows loaded")
    w("")
    scope = "a.source_id = 'aic'"
    table(["Table", "Chicago rows"], [
        ["`core.artwork`", n_art],
        ["`core.artwork_constituent`", one(f"SELECT count(*) FROM core.artwork_constituent x JOIN core.artwork a USING (artwork_id) WHERE {scope}")],
        ["`core.constituent_source_id` (crosswalk)", one("SELECT count(*) FROM core.constituent_source_id WHERE source_id = 'aic'")],
        ["`core.artwork_place`", one(f"SELECT count(*) FROM core.artwork_place x JOIN core.artwork a USING (artwork_id) WHERE {scope}")],
        ["`core.place` (`origin_text`)", one("SELECT count(*) FROM core.place WHERE place_type = 'origin_text'")],
        ["`core.artwork_term`", one(f"SELECT count(*) FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE {scope}")],
        ["`core.artwork_acquisition`", one(f"SELECT count(*) FROM core.artwork_acquisition x JOIN core.artwork a USING (artwork_id) WHERE {scope}")],
        ["`core.provenance_event`", one(f"SELECT count(*) FROM core.provenance_event x JOIN core.artwork a USING (artwork_id) WHERE {scope}")],
        ["artworks with `extra`", one(f"SELECT count(*) FROM core.artwork a WHERE {scope} AND extra IS NOT NULL")],
    ])
    w(f"`artwork.extra`: {one('SELECT count(DISTINCT k) FROM core.artwork, jsonb_object_keys(extra) k WHERE source_id = %s', 'aic')} "
      f"distinct keys, average {one('SELECT round(avg(pg_column_size(extra))) FROM core.artwork WHERE source_id = %s', 'aic')} B stored per artwork.")
    w("")
    table(["Rule applied (counted, not repaired)", "Count"], sorted(n.items()))

    w("## 2. Identity (D2)")
    w("")
    n_agents = one("SELECT count(*) FROM raw.aic_agents")
    merged = n["agents merged into an existing constituent (name_dates)"]
    w(f"- Chicago agents: {n_agents:,}; every one has a crosswalk row.")
    w(f"- **Merged by name, birth year and death year (one candidate):** {merged:,} ({pct(merged, n_agents)}).")
    w(f"- Not merged, more than one candidate: {n['agents with more than one candidate: not merged (ambiguous)']:,}.")
    w(f"- New `source_key` constituents: {n['agents loaded as new constituents (source_key)']:,}; flagged anonymous by the Met's rule: "
      f"{one('SELECT count(*) FROM core.constituent WHERE identity_basis = %s AND is_anonymous', 'source_key'):,}.")
    w(f"- Merged constituents used by a Chicago artwork and by a Met artwork: "
      f"{one('''SELECT count(*) FROM core.constituent_source_id w WHERE w.source_id = 'aic' AND w.match_basis = 'name_dates'
                AND EXISTS (SELECT 1 FROM core.artwork_constituent x JOIN core.artwork a USING (artwork_id) WHERE x.constituent_id = w.constituent_id AND a.source_id = 'aic')
                AND EXISTS (SELECT 1 FROM core.artwork_constituent x JOIN core.artwork a USING (artwork_id) WHERE x.constituent_id = w.constituent_id AND a.source_id = 'met')'''):,}.")
    w("- Upper bracket, not applied (PROFILE-aic.md §3): name and birth year would match 3,551 agents, name alone 4,846.")
    w("")

    w("## 3. Provenance (D7)")
    w("")
    resolved = sum(1 for e in prov if e[2])
    w(f"- Artworks with a provenance text: {len(prov_raw):,} of {n_art:,} ({pct(len(prov_raw), n_art)}).")
    w(f"- Events (segments): {len(prov):,}; median per artwork "
      f"{one('SELECT percentile_disc(0.5) WITHIN GROUP (ORDER BY c) FROM (SELECT count(*) c FROM core.provenance_event GROUP BY artwork_id) t')}.")
    w(f"- With a year: {sum(1 for e in prov if e[4] is not None):,} ({pct(sum(1 for e in prov if e[4] is not None), len(prov))}).")
    w(f"- **Resolved to a party (exact, unique name):** {resolved:,} ({pct(resolved, len(prov))}).")
    w(f"- Segments with an unbalanced bracket (a `;` inside a bracketed note, split by the rule): "
      f"{sum(1 for e in prov if e[3].count('[') != e[3].count(']')):,}.")
    w("")
    table(["Most frequent resolved owners", "Events"],
          q("SELECT p.name, count(*)::int FROM core.provenance_event e JOIN core.party p USING (party_id) GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10"))
    w("Ten parses next to their source text (the first ten artworks, in load order, with more than one segment):")
    w("")
    for oid, t, ev in samples:
        w(f"- **artwork {oid}:** `{t[:400]}{'…' if len(t) > 400 else ''}`")
        for seq, owner, y0, y1, name in ev:
            w(f"  - {seq}. years {y0 if y0 is not None else '—'}–{y1 if y1 is not None else '—'}; name `{name}`"
              f"{' → party' if name and provenance.resolver(conn)(name) else ''}; text `{owner[:160]}`")
    w("")

    w("## 4. Terms (D4): collisions of the generic design")
    w("")
    multi = sorted(k for k, kinds in terms.items() if len(kinds) > 1)
    table(["", "Labels"], [
        ["Chicago labels used under more than one kind", len(multi)],
        ["Chicago labels equal to a Met term (same term row: one label, both sources)",
         one("""SELECT count(DISTINCT t.term_id) FROM core.term t
                WHERE EXISTS (SELECT 1 FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'aic')
                  AND EXISTS (SELECT 1 FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'met')""")],
        ["Chicago labels equal to a Met term only when case is ignored (two term rows)",
         one("""SELECT count(*) FROM core.term c WHERE EXISTS (SELECT 1 FROM core.artwork_term x JOIN core.artwork a USING (artwork_id)
                    WHERE x.term_id = c.term_id AND a.source_id = 'aic')
                AND EXISTS (SELECT 1 FROM core.term m JOIN core.artwork_term x USING (term_id) JOIN core.artwork a USING (artwork_id)
                    WHERE a.source_id = 'met' AND lower(m.label) = lower(c.label) AND m.term_id <> c.term_id)""")],
    ])
    table(["Kinds of one label (most frequent pairs)", "Labels"],
          collections.Counter(" + ".join(sorted(terms[k])) for k in multi).most_common(8))
    w(f"Examples of labels under more than one kind: {', '.join(f'`{k}`' for k in multi[:12])}.")
    w("")
    table(["Shared Met/Chicago term, most used", "Met kinds", "Chicago kinds", "Artworks"],
          q("""SELECT t.label,
                      (SELECT string_agg(DISTINCT x.term_kind, ', ') FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'met'),
                      (SELECT string_agg(DISTINCT x.term_kind, ', ') FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'aic'),
                      (SELECT count(*)::int FROM core.artwork_term x WHERE x.term_id = t.term_id)
               FROM core.term t
               WHERE EXISTS (SELECT 1 FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'aic')
                 AND EXISTS (SELECT 1 FROM core.artwork_term x JOIN core.artwork a USING (artwork_id) WHERE x.term_id = t.term_id AND a.source_id = 'met')
               ORDER BY 4 DESC LIMIT 10"""))

    w("## 5. Places (D1)")
    w("")
    eq = q("""SELECT count(*)::int, coalesce(sum(n), 0)::int FROM (
                SELECT o.name, (SELECT count(*) FROM core.artwork_place x WHERE x.place_id = o.place_id) n FROM core.place o
                WHERE o.place_type = 'origin_text' AND EXISTS (SELECT 1 FROM core.place m WHERE m.place_type <> 'origin_text' AND m.name = o.name)) t""")[0]
    n_origin = one("SELECT count(*) FROM core.place WHERE place_type = 'origin_text'")
    w(f"- Chicago origin names: {n_origin:,}, each one `core.place` row with no parent.")
    w(f"- **Equal to a Met place name:** {eq[0]:,} names ({pct(eq[0], n_origin)}), carried by {eq[1]:,} Chicago artworks. "
      "They are separate rows: cross-source place identity is unresolved, so \"in Japan\" over both sources has to be asked twice.")
    w("")

    w("## 6. Credit lines")
    w("")
    n_lines = one("SELECT count(*) FROM core.artwork WHERE source_id = 'aic' AND credit_line IS NOT NULL")
    parsed = one("SELECT count(DISTINCT x.artwork_id) FROM core.artwork_acquisition x JOIN core.artwork a USING (artwork_id) WHERE a.source_id = 'aic'")
    w(f"- With a credit line: {n_lines:,}; at least one party parsed: {parsed:,} ({pct(parsed, n_lines)}), parser `{PARSER}`.")
    w(f"- Segments unmatched: {sum(unmatched.values()):,} ({len(unmatched):,} distinct).")
    w("")

    w("## 7. Timing")
    w("")
    w("The scoped delete removed: " + ", ".join(f"{t} {v:,}" for t, v in deleted.items()) + ".")
    w("")
    table(["Phase", "Seconds"], [["Delete Chicago's rows and orphaned shared entities", f"{times['scoped_delete_s']:.1f}"],
                                 ["Read `raw.aic_*` and transform", f"{times['read_transform_s']:.1f}"],
                                 ["Load `core.*`, resolve provenance, VACUUM ANALYZE", f"{times['load_s']:.1f}"],
                                 ["Total", f"{times['total_s']:.1f}"]])
    OUT.write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
