"""Ingest: raw.met_objects -> core.* (the Met only), then write reports/INGEST-met.md.

Rerunnable and scoped by source: only the Met's rows are deleted and reloaded
(ingest/scoped.py). Shared entities (constituents, parties, places, terms) are
deleted only when no other source references them, and inserted with ON CONFLICT
DO NOTHING, so an entity another source already holds keeps its row.
Every value is trimmed first, then an empty value becomes NULL (decision D).
Rows or elements the schema cannot take are skipped and counted, never
repaired. All rule numbers (#1..#14) refer to reports/INGEST-met.md "Profile vs schema".

IDs are deterministic (uuid5 of each entity's identity key), so a rerun over
the same raw table produces the same rows.
"""

import collections
import pathlib
import re
import sys
import time
import unicodedata
import uuid

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import met_to_raw  # noqa: E402
import scoped  # noqa: E402

OUT = pathlib.Path("reports/INGEST-met.md")
PARSER = "v0-regex"
NS = uuid.UUID("6f1c2a1e-6d0b-4d55-9a57-6d6f64656c73")
YEAR = re.compile(r"^(-?\d{4})")
ANON = re.compile(r"^(unknown|anonymous|unidentified)", re.IGNORECASE)
PLACEHOLDER_ULAN = "(not assigned)"
LEVELS = ["country", "region", "subregion", "state", "county", "city", "locale"]  # the chain, outermost first
OFF_CHAIN = ["locus", "excavation", "river"]
CREDIT_RULES = [  # (mode, party_kind, pattern on one comma/semicolon segment; group 1 = party name, if any)
    ("gift", "person", re.compile(r"^Gift of (.+)$")),
    ("bequest", "person", re.compile(r"^Bequest of (.+)$")),
    ("purchase", None, re.compile(r"^Purchase\b")),
    ("fund", "fund", re.compile(r"^(.+ Fund)$")),
    ("collection", "collection", re.compile(r"^(.+ Collection)$")),
]
YEAR_SEGMENT = re.compile(r"^\d{4}(?:[–-]\d{2,4})?$")
TRAILING_YEAR = re.compile(r"(\d{4})\s*$")

COLS = [
    "load_row", "object_id", "object_number", "title", "object_name", "classification", "department", "medium", "dimensions",
    "object_date", "object_begin_date", "object_end_date", "culture", "period", "dynasty", "reign", "credit_line",
    "accessionyear", "is_public_domain", "constituent_id",
    "artist_role", "artist_prefix", "artist_display_name", "artist_display_bio", "artist_suffix", "artist_alpha_sort",
    "artist_nationality", "artist_begin_date", "artist_end_date", "artist_gender", "artist_ulan_url", "artist_wikidata_url",
    "geography_type", *LEVELS, *OFF_CHAIN, "tags", "tags_aat_url", "tags_wikidata_url",
]
ARTIST = ["artist_role", "artist_prefix", "artist_display_name", "artist_display_bio", "artist_suffix", "artist_alpha_sort",
          "artist_nationality", "artist_begin_date", "artist_end_date", "artist_gender", "artist_ulan_url", "artist_wikidata_url"]


def clean(v):
    v = (v or "").strip()
    return v or None


def title_parts(t):
    """D5, the Met's reader rule: `original|display`, split at the first `|` (migration 004 does the same)."""
    if t and "|" in t:
        original, display = t.split("|", 1)
        return display.strip(" ") or None, original.strip(" ") or None
    return t, None


def norm(v):
    return " ".join(unicodedata.normalize("NFC", v).split())


def uid(*parts):
    return uuid.uuid5(NS, "\x1f".join("" if p is None else str(p) for p in parts))


def year(v):
    m = YEAR.match(v) if v else None
    return int(m.group(1)) if m else None


def mode_of(counter):
    """Most frequent value, ties broken by the smallest value; None if no values."""
    if not counter:
        return None
    return min(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))[0]


class Stats:
    def __init__(self):
        self.n = collections.Counter()
        self.samples = collections.defaultdict(list)

    def add(self, key, sample=None, k=1):
        self.n[key] += k
        if sample is not None and len(self.samples[key]) < 5:
            self.samples[key].append(sample)


def parse_credit(line):
    """v0: split on , and ; then match each segment against CREDIT_RULES."""
    parties, unmatched, modes_only = [], [], []
    for seg in (s.strip() for s in re.split(r"[,;]", line)):
        if not seg or YEAR_SEGMENT.match(seg):
            continue
        for mode, kind, rx in CREDIT_RULES:
            m = rx.match(seg)
            if m:
                if kind is None:
                    modes_only.append(seg)
                else:
                    parties.append((mode, kind, norm(m.group(1))))
                break
        else:
            unmatched.append(seg)
    y = TRAILING_YEAR.search(line)
    return parties, unmatched, modes_only, int(y.group(1)) if y else None


def transform(rows, st):
    art, cons, ac, places, ap, terms, at, parties, acq = [], {}, {}, {}, {}, {}, {}, {}, []
    credit_unparsed = collections.Counter()
    unmatched_segments = collections.Counter()
    aat_pairs = collections.Counter()
    for r in rows:
        r = dict(zip(COLS, r))
        aid = uid("artwork", "met", r["object_id"])
        oid = r["object_id"]

        # --- artwork (#3, #9, #13)
        b, e = clean(r["object_begin_date"]), clean(r["object_end_date"])
        b, e = (int(b) if b else None), (int(e) if e else None)
        if b is not None and e is not None and b > e:
            st.add("#3 artwork begin > end: years loaded as NULL", (oid, r["object_date"], b, e))
            b = e = None
        acc = clean(r["accessionyear"])
        acc_y = year(acc)
        if acc and not re.fullmatch(r"-?\d{4}", acc):
            st.add("#9 accession year: leading year taken from a longer value" if acc_y is not None else "#9 accession year unparsed: NULL", (oid, acc))
        pd = {"True": True, "False": False}.get(clean(r["is_public_domain"]))
        art.append((aid, "met", oid, clean(r["object_number"]), *title_parts(clean(r["title"])), clean(r["object_name"]), clean(r["classification"]),
                    clean(r["department"]), clean(r["medium"]), clean(r["dimensions"]), clean(r["object_date"]), b, e,
                    clean(r["culture"]), clean(r["period"]), clean(r["dynasty"]), clean(r["reign"]), clean(r["credit_line"]),
                    acc_y, pd, clean(r["constituent_id"])))

        # --- constituents (#1, #2, #4, #5, #6, #7, #8, #13)
        if r["artist_display_name"]:
            k = len(r["artist_display_name"].split("|"))
            lists = {c: (r[c].split("|") if r[c] else [""] * k) for c in ARTIST}
            if any(len(v) != k for v in lists.values()):
                st.add("artist lists not parallel: row skipped", (oid,))
            else:
                for i in range(k):
                    el = {c: clean(lists[c][i]) for c in ARTIST}
                    for c in ARTIST:
                        if lists[c][i] and not lists[c][i].strip():
                            st.n[f"#13 spaces-only element: {c}"] += 1
                    name = el["artist_display_name"]
                    if not name:
                        st.add("#7 empty display name: element skipped", (oid, i + 1, r["artist_display_name"]))
                        continue
                    if not el["artist_role"]:
                        st.add("artist element with empty role: skipped", (oid, i + 1, name))
                        continue
                    ulan, wd = el["artist_ulan_url"], el["artist_wikidata_url"]
                    if ulan == PLACEHOLDER_ULAN:
                        st.n["#5 ULAN placeholder '(not assigned)' -> NULL"] += 1
                        ulan = None
                    if wd == PLACEHOLDER_ULAN:
                        st.n["#5 Wikidata placeholder '(not assigned)' -> NULL"] += 1
                        wd = None
                    if ANON.match(name):
                        basis, key = "anonymous", norm(name)
                    elif ulan:
                        basis, key = "ulan", ulan
                    elif wd:
                        basis, key = "wikidata", wd
                    else:
                        basis, key = "name_bio", (norm(name), norm(el["artist_display_bio"] or ""))
                    cid = uid("constituent", basis, key)
                    bd, ed = el["artist_begin_date"], el["artist_end_date"]
                    by, dy = year(bd), year(ed)
                    for label, raw, y in (("begin", bd, by), ("end", ed, dy)):
                        if raw and not re.fullmatch(r"-?\d{4}", raw):
                            st.add(f"#8 artist {label} date: leading year taken from a longer value" if y is not None
                                   else f"#8 artist {label} date unparsed: NULL", (oid, name, raw))
                    if dy == 9999:
                        st.n["#8 artist end date 9999 (still living) -> NULL"] += 1
                        dy = None
                    if by is not None and dy is not None and by > dy:
                        st.add("#4 element birth > death (before resolution)", (oid, name, by, dy))
                    c = cons.setdefault(cid, {"basis": basis, "attrs": collections.defaultdict(collections.Counter)})
                    for attr, v in (("display_name", name), ("alpha_sort", el["artist_alpha_sort"]), ("nationality", el["artist_nationality"]),
                                    ("bio_display", el["artist_display_bio"]), ("gender", el["artist_gender"]), ("ulan_uri", ulan),
                                    ("wikidata_uri", wd), ("birth_year", by), ("death_year", dy)):
                        if v is not None:
                            c["attrs"][attr][v] += 1
                    link = (aid, cid, el["artist_role"])
                    if link in ac:
                        st.add("#6 duplicate (artwork, constituent, role): removed", (oid, name, el["artist_role"]))
                    else:
                        ac[link] = (el["artist_prefix"], el["artist_suffix"], i + 1)

        # --- places (#10, #14)
        types = r["geography_type"].split("|") if clean(r["geography_type"]) else []
        lv = [(t, r[t].split("|")) for t in LEVELS if clean(r[t])]
        if any(clean(r[t]) for t in OFF_CHAIN):
            st.n["places: row with locus, excavation or river (not in the chain, not loaded)"] += 1
        if not lv:
            if types:
                st.add("#10 Geography Type but no place: row skipped", (oid, r["geography_type"]))
        elif not (agree := all(len(v) == max(len(x) for _, x in lv) for _, v in lv)
                           and (not types or len(types) == max(len(x) for _, x in lv))):
            # Counts disagree: no chain can be built without guessing; the row stays only in raw.
            st.add("#10 counts disagree: row's places skipped (kept in raw)", (oid, r["geography_type"], " / ".join(r[t] for t in LEVELS)))
        else:
            k = max(len(v) for _, v in lv)
            if not types:
                st.add("#10 place but no Geography Type: relation 'unspecified'", (oid,))
            for pos in range(k):
                parent = None
                for t, vals in lv:
                    name = clean(vals[pos]) if pos < len(vals) else None
                    if name:
                        pid = uid("place", parent, name, t)
                        places.setdefault(pid, (name, t, parent))
                        parent = pid
                if parent is None:
                    continue
                rel = clean(types[pos]) if types else None
                if types and rel is None:
                    st.n["#10 empty Geography Type element: relation 'unspecified'"] += 1
                link = (aid, parent, rel or "unspecified")
                if link in ap:
                    st.n["places: duplicate (artwork, place, relation) removed"] += 1
                else:
                    ap[link] = None

        # --- terms (#11, #12)
        if clean(r["tags"]):
            tl, al, wl = (r[c].split("|") for c in ("tags", "tags_aat_url", "tags_wikidata_url"))
            if not (len(tl) == len(al) == len(wl)):
                st.add("tag lists not parallel: row's tags skipped", (oid,))
            else:
                for t, a, wdu in zip(tl, al, wl):
                    t, a, wdu = clean(t), clean(a), clean(wdu)
                    if not t:
                        st.n["empty tag element: skipped"] += 1
                        continue
                    if a:
                        aat_pairs[(aid, a)] += 1
                    key = norm(t)
                    term = terms.setdefault(key, {"aat": collections.Counter(), "wd": collections.Counter(), "kinds": set()})
                    term["kinds"].add("subject")
                    if a:
                        term["aat"][a] += 1
                    if wdu:
                        term["wd"][wdu] += 1
                    link = (aid, uid("term", key), "subject")
                    if link in at:
                        st.add("#11 duplicate (artwork, term, 'subject'): removed", (oid, key))
                    at[link] = None
        if clean(r["classification"]):
            for v in r["classification"].split("|"):
                v = clean(v)
                if not v:
                    st.n["#12 empty classification element: skipped"] += 1
                    continue
                key = norm(v)
                terms.setdefault(key, {"aat": collections.Counter(), "wd": collections.Counter(), "kinds": set()})["kinds"].add("classification")
                link = (aid, uid("term", key), "classification")
                if link in at:
                    st.n["#12 duplicate classification value on one artwork: removed"] += 1
                else:
                    st.n["#12 classification values loaded as terms"] += 1
                at[link] = None

        # --- acquisitions
        line = clean(r["credit_line"])
        if line:
            found, unmatched, modes_only, y = parse_credit(line)
            for seg in unmatched:
                unmatched_segments[seg] += 1
            st.n["credit: segments unmatched"] += len(unmatched)
            st.n["credit: Purchase segments (mode found, no party named)"] += len(modes_only)
            if not found:
                credit_unparsed[line] += 1
            for seq, (mode, kind, name) in enumerate(found, 1):
                pid = uid("party", kind, name)
                parties.setdefault(pid, (name, kind))
                acq.append((aid, seq, pid, mode, y, PARSER))
    st.n["#11 duplicate (artwork, AAT URI) pairs: AAT identity (001)"] = sum(1 for v in aat_pairs.values() if v > 1)
    return art, cons, ac, places, ap, terms, at, parties, acq, credit_unparsed, unmatched_segments


def resolve_constituents(cons, st):
    out = []
    for cid, c in cons.items():
        a = {k: mode_of(v) for k, v in c["attrs"].items()}
        if len(c["attrs"]["display_name"]) > 1:
            st.n[f"constituents with more than one display name ({c['basis']})"] += 1
        by, dy = a.get("birth_year"), a.get("death_year")
        if by is not None and dy is not None and by > dy:
            st.add("#4 constituent birth > death: years loaded as NULL", (a["display_name"], by, dy))
            by = dy = None
        out.append((cid, a["display_name"], a.get("alpha_sort"), a.get("nationality"), by, dy, a.get("bio_display"),
                    a.get("gender"), a.get("ulan_uri"), a.get("wikidata_uri"), c["basis"], c["basis"] == "anonymous"))
    return out


def main():
    t0 = time.monotonic()
    st = Stats()
    with psycopg.connect() as conn:
        if not conn.execute("SELECT to_regclass('raw.met_objects')").fetchone()[0]:
            print("raw.met_objects missing: loading it first")
            met_to_raw.load()
        with conn.cursor(name="raw") as cur:
            cur.itersize = 20000
            cur.execute(f"SELECT {', '.join(COLS)} FROM raw.met_objects ORDER BY load_row")
            art, cons, ac, places, ap, terms, at, parties, acq, credit_unparsed, unmatched_segments = transform(cur, st)
    t_read = time.monotonic()
    constituents = resolve_constituents(cons, st)
    term_rows = [(uid("term", k), k, mode_of(v["aat"]), mode_of(v["wd"])) for k, v in terms.items()]
    st.n["#11 labels with more than one AAT URI (most frequent kept)"] = sum(1 for v in terms.values() if len(v["aat"]) > 1)
    st.n["#12 labels used both as tag and classification"] = sum(1 for v in terms.values() if len(v["kinds"]) > 1)

    with psycopg.connect() as conn:
        deleted = scoped.delete_source(conn, "met")
    t_delete = time.monotonic()
    copy, shared = scoped.copy, scoped.copy_shared
    with psycopg.connect() as conn, conn.cursor() as cur:  # one transaction per batch
        cur.execute("INSERT INTO core.source VALUES ('met', 'The Metropolitan Museum of Art', 'CC0') "
                    "ON CONFLICT (source_id) DO UPDATE SET name = EXCLUDED.name, license = EXCLUDED.license")
        copy(cur, "artwork", ["artwork_id", "source_id", "source_object_id", "accession_number", "title_display", "title_original", "object_name", "classification",
                              "department", "medium_display", "dimensions_display", "date_display", "begin_year", "end_year", "culture",
                              "period", "dynasty", "reign", "credit_line", "accession_year", "is_public_domain", "source_constituent_ids_raw"], art)
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "constituent", ["constituent_id", "display_name", "alpha_sort", "nationality", "birth_year", "death_year", "bio_display",
                                  "gender", "ulan_uri", "wikidata_uri", "identity_basis", "is_anonymous"], constituents)
        copy(cur, "artwork_constituent", ["artwork_id", "constituent_id", "role", "attribution_qualifier", "role_suffix", "display_order"],
             (k + v for k, v in ac.items()))
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "place", ["place_id", "name", "place_type", "parent_place_id"], ((k, *v) for k, v in places.items()))
        copy(cur, "artwork_place", ["artwork_id", "place_id", "relation"], ap.keys())
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "term", ["term_id", "label", "aat_uri", "wikidata_uri"], term_rows)
        copy(cur, "artwork_term", ["artwork_id", "term_id", "term_kind"], at.keys())
    with psycopg.connect() as conn, conn.cursor() as cur:
        shared(cur, "party", ["party_id", "name", "party_kind"], ((k, *v) for k, v in parties.items()))
        copy(cur, "artwork_acquisition", ["artwork_id", "seq", "party_id", "mode", "year", "parser_version"], acq)
    scoped.vacuum()
    t_load = time.monotonic()
    print("deleted before reload: " + ", ".join(f"{t} {n}" for t, n in deleted.items()))

    with psycopg.connect() as conn:
        import ingest_report
        ingest_report.write(conn, OUT, st, credit_unparsed, unmatched_segments,
                     {"read_transform_s": t_read - t0, "scoped_delete_s": t_delete - t_read, "load_s": t_load - t_delete, "total_s": t_load - t0})
    print(f"ingest done in {t_load - t0:.1f} s; wrote {OUT}")


if __name__ == "__main__":
    main()
