"""Profile Chicago's raw tables (raw.aic_*) against the current core schema; write reports/PROFILE-aic.md.

Facts only: counts, rates, samples, and the Met's credit-line parser (v0)
applied unchanged. No mapping is proposed. "Filled" means not null, "", [] or {}.
Samples are the most frequent filled values, ties broken by value (or, for
provenance, the first ten by md5 of the id), so the report is the same on every
run over the same tables. `description` is never loaded (ingest/aic_to_raw.py).
"""

import collections
import json
import pathlib
import re
import sys

import psycopg

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from credit_line import parse_v0 as parse_credit  # noqa: E402  (v0, unchanged)

OUT = pathlib.Path("reports/PROFILE-aic.md")
MANIFEST = pathlib.Path("data/raw/MANIFEST.json")
FILLED = "value NOT IN ('null'::jsonb, '\"\"'::jsonb, '[]'::jsonb, '{}'::jsonb)"
NAME = "regexp_replace(btrim(normalize({}, NFC)), '\\s+', ' ', 'g')"

# The core column (or table) that holds the same fact today. For this profile only: not a mapping.
HOME = {
    "artworks": {"id": "artwork.source_object_id", "main_reference_number": "artwork.accession_number", "title": "artwork.title",
                 "artwork_type_title": "artwork.object_name (partial)", "classification_title": "artwork.classification",
                 "department_title": "artwork.department", "medium_display": "artwork.medium_display",
                 "dimensions": "artwork.dimensions_display", "date_display": "artwork.date_display", "date_start": "artwork.begin_year",
                 "date_end": "artwork.end_year", "credit_line": "artwork.credit_line → artwork_acquisition",
                 "fiscal_year": "artwork.accession_year (partial: fiscal, not calendar)", "is_public_domain": "artwork.is_public_domain",
                 "place_of_origin": "place + artwork_place", "artist_id": "artwork_constituent", "artist_ids": "artwork_constituent",
                 "artist_title": "constituent.display_name", "artist_titles": "constituent.display_name",
                 "artist_display": "constituent.bio_display (partial: name and bio in one string)",
                 "classification_id": "term + artwork_term", "classification_ids": "term + artwork_term",
                 "classification_titles": "term + artwork_term", "term_titles": "term + artwork_term (tag)",
                 "subject_titles": "term + artwork_term (tag)", "provenance_text": "provenance_event (no parser yet)"},
    "agents": {"id": "constituent_source_id.source_constituent_id", "title": "constituent.display_name",
               "sort_title": "constituent.alpha_sort", "birth_date": "constituent.birth_year",
               "death_date": "constituent.death_year", "ulan_id": "constituent.ulan_uri", "wikidata_id": "constituent.wikidata_uri"},
}
GROUPS = {  # what the fields with no home describe
    "Alternative ids and titles (multi-valued companions of a homed field)":
        ["alt_titles", "alt_artist_ids", "alt_classification_ids", "alt_image_ids", "alt_material_ids", "alt_style_ids",
         "alt_subject_ids", "alt_technique_ids"],
    "Vocabulary links with no table (style, subject, material, technique, theme)":
        ["style_id", "style_ids", "style_title", "style_titles", "subject_id", "subject_ids", "material_id", "material_ids",
         "material_titles", "technique_id", "technique_ids", "technique_titles", "theme_titles", "artwork_type_id",
         "nomisma_id", "date_qualifier_id", "date_qualifier_title"],
    "Cataloguing text": ["inscriptions", "publication_history", "exhibition_history", "catalogue_display", "edition",
                         "short_description", "dimensions_detail", "copyright_notice", "on_loan_display"],
    "Where it is (gallery, map, website sections)":
        ["gallery_id", "gallery_title", "is_on_view", "latitude", "longitude", "latlon", "section_ids", "section_titles", "site_ids"],
    "Images and media": ["image_id", "iiif_url", "thumbnail", "color", "colorfulness", "is_zoomable", "max_zoom_window_size",
                         "has_advanced_imaging", "has_multimedia_resources", "has_educational_resources", "sound_ids", "video_ids",
                         "text_ids", "document_ids"],
    "Website and search": ["api_link", "api_model", "boost_rank", "is_boosted", "has_not_been_viewed_much", "suggest_autocomplete_all",
                           "suggest_autocomplete_boosted", "category_ids", "category_titles", "publishing_verification_level"],
    "Record metadata": ["source_updated_at", "updated_at", "license_text", "license_links", "department_id",
                        "internal_department_id", "fiscal_year_deaccession", "classification_ids_original"],
    "Agent facts with no column": ["is_artist", "agent_type_id", "agent_type_title", "archives", "vocab_ids"],
}

out = []
w = out.append


def table(headers, rows):
    w("| " + " | ".join(headers) + " |")
    w("|" + "|".join("---" for _ in headers) + "|")
    for r in rows:
        w("| " + " | ".join(fmt(x) for x in r) + " |")
    w("")


def fmt(x):
    if isinstance(x, float):
        return f"{x:.2f}"
    if isinstance(x, int):
        return f"{x:,}"
    return str(x).replace("|", "\\|").replace("\n", "\\n")


def pct(a, b):
    return f"{100 * a / b:.2f}%" if b else "n/a"


def fields(c, entity):
    t = f"raw.aic_{entity}"
    n = c.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
    stats = c.execute(f"""
        SELECT key, count(*) FILTER (WHERE {FILLED}), string_agg(DISTINCT jsonb_typeof(value), ', '),
               count(DISTINCT value) FILTER (WHERE {FILLED})
        FROM {t}, jsonb_each(doc) GROUP BY key ORDER BY key""").fetchall()
    samples = collections.defaultdict(list)
    for key, v in c.execute(f"""
        SELECT key, v FROM (SELECT key, left(value::text, 60) v,
                                   row_number() OVER (PARTITION BY key ORDER BY count(*) DESC, value::text) r
                            FROM {t}, jsonb_each(doc) WHERE {FILLED} GROUP BY key, value) s
        WHERE r <= 3 ORDER BY key, r"""):
        samples[key].append(f"`{v}`")
    w(f"{len(stats)} fields over {n:,} records, alphabetical. `description` was removed before loading.")
    w("")
    table(["Field", "Filled", "JSON types", "Distinct filled values", "Most frequent values (first 60 characters)"],
          [[f"`{k}`", pct(f, n), ty, d, "; ".join(samples[k])] for k, f, ty, d in stats])
    return [k for k, *_ in stats]


def main():
    m = json.loads(MANIFEST.read_text())["artic-api-data.tar.bz2"]
    load = m["raw_load"]
    with psycopg.connect() as c:
        one = lambda sql, *a: c.execute(sql, a or None).fetchone()[0]  # noqa: E731
        q = lambda sql, *a: c.execute(sql, a or None).fetchall()  # noqa: E731

        w("# PROFILE: Art Institute of Chicago, raw tables against the current schema")
        w("")
        w("Generated by `make profile-aic` (`ingest/aic_profile.py`) from `raw.aic_*` (`make ingest-aic-raw`) and `core.*` (the Met). "
          "Facts only; no mapping is proposed. Filled: not null, `\"\"`, `[]` or `{}`.")
        w("")
        w("## 0. The load")
        w("")
        w(f"- Dump: `artic-api-data.tar.bz2`, sha256 `{load['sha256_verified']}` (verified against the fetch), "
          f"Last-Modified {load['dump_date_last_modified']}, the dump repository's last commit {load['dump_git_commit_date']}.")
        w(f"- Loaded {load['loaded_at']}: one `jsonb` document per record, with the source file name and a load row number.")
        for e, x in load["not_loaded"].items():
            w(f"- Not loaded: `{e}`, {x['records_in_dump']:,} records: {x['reason']}.")
        w("")
        table(["Table", "Records", "`description` keys removed"],
              [[f"`raw.{t}`", n, load["description_keys_removed"][t]] for t, n in load["records"].items()])

        w("## 1. Artwork fields")
        w("")
        art_keys = fields(c, "artworks")
        w("## 2. Agent fields")
        w("")
        agent_keys = fields(c, "agents")

        # 3. identity
        n_agents = one("SELECT count(*) FROM raw.aic_agents")
        used = "(SELECT DISTINCT x::text::bigint id FROM raw.aic_artworks, jsonb_array_elements(doc -> 'artist_ids') x)"
        n_used = one(f"SELECT count(*) FROM {used} u")
        aname, mname = NAME.format("g.doc ->> 'title'"), NAME.format("c.display_name")
        rules = {
            "ULAN id equals the Met's ULAN URI": "c.ulan_uri = 'http://vocab.getty.edu/page/ulan/' || (g.doc ->> 'ulan_id')",
            "Wikidata id equals the Met's Wikidata URI": "c.wikidata_uri = 'https://www.wikidata.org/wiki/' || (g.doc ->> 'wikidata_id')",
            "Name, birth year and death year all equal (both years present)":
                f"{aname} = {mname} AND (g.doc ->> 'birth_date')::int = c.birth_year AND (g.doc ->> 'death_date')::int = c.death_year",
            "Name and birth year equal": f"{aname} = {mname} AND (g.doc ->> 'birth_date')::int = c.birth_year",
            "Name equal, nothing else": f"{aname} = {mname}",
        }
        rows = []
        for label, cond in rules.items():
            r = c.execute(f"""
                WITH m AS (SELECT g.doc ->> 'id' aid, count(DISTINCT c.constituent_id) k FROM raw.aic_agents g
                           JOIN core.constituent c ON {cond} GROUP BY 1)
                SELECT count(*), count(*) FILTER (WHERE k > 1),
                       count(*) FILTER (WHERE aid::bigint IN (SELECT id FROM {used} u)) FROM m""").fetchone()
            rows.append([label, r[0], pct(r[0], n_agents), r[1], r[2], pct(r[2], n_used)])
        w("## 3. Identity: which Chicago agents would merge with a Met constituent")
        w("")
        w(f"Chicago agents: {n_agents:,}; referenced as an artist (`artist_ids`) by at least one artwork: {n_used:,}. "
          f"With a ULAN id: {one('SELECT count(*) FROM raw.aic_agents WHERE doc ->> %s IS NOT NULL', 'ulan_id')}; "
          f"with a Wikidata id: {one('SELECT count(*) FROM raw.aic_agents WHERE doc ->> %s IS NOT NULL', 'wikidata_id')}. "
          f"Met constituents with a ULAN URI: {one('SELECT count(*) FROM core.constituent WHERE ulan_uri IS NOT NULL'):,}; "
          f"with a Wikidata URI: {one('SELECT count(*) FROM core.constituent WHERE wikidata_uri IS NOT NULL'):,}.")
        w("")
        w("Names compared after NFC normalization, trimming and collapsing whitespace; case-sensitive. "
          "A Chicago agent counts once however many Met constituents it matches; \"ambiguous\" is the number matching more than one.")
        w("")
        table(["Rule", "Chicago agents matched", "of all agents", "ambiguous (> 1 Met constituent)",
               "matched and used by an artwork", "of agents used"], rows)
        w("Chicago agent types:")
        w("")
        table(["`agent_type_title`", "Agents"], q("SELECT coalesce(doc ->> 'agent_type_title', '(null)'), count(*)::int "
                                                  "FROM raw.aic_agents GROUP BY 1 ORDER BY 2 DESC LIMIT 12"))

        # 4. provenance
        n_art = one("SELECT count(*) FROM raw.aic_artworks")
        prov = "doc ->> 'provenance_text'"
        n_prov = one(f"SELECT count(*) FROM raw.aic_artworks WHERE nullif(btrim({prov}), '') IS NOT NULL")
        w("## 4. Provenance")
        w("")
        w(f"`provenance_text` filled: {n_prov:,} of {n_art:,} artworks ({pct(n_prov, n_art)}). "
          f"The Met has none: `core.provenance_event` holds {one('SELECT count(*) FROM core.provenance_event'):,} rows.")
        w("")
        lens = q(f"SELECT percentile_disc(ARRAY[0.5, 0.9, 0.99, 1.0]) WITHIN GROUP (ORDER BY length({prov})) "
                 f"FROM raw.aic_artworks WHERE nullif(btrim({prov}), '') IS NOT NULL")[0][0]
        segs = q(f"SELECT percentile_disc(ARRAY[0.5, 0.9, 1.0]) WITHIN GROUP (ORDER BY array_length(string_to_array({prov}, ';'), 1)) "
                 f"FROM raw.aic_artworks WHERE nullif(btrim({prov}), '') IS NOT NULL")[0][0]
        w(f"- Length in characters: median {lens[0]:,}, p90 {lens[1]:,}, p99 {lens[2]:,}, max {lens[3]:,}.")
        w(f"- Segments split on `;`: median {segs[0]}, p90 {segs[1]}, max {segs[2]}.")
        w("")
        markers = {"`;` (segment separator)": ";", "a four-digit year": r"\m1[0-9]{3}\M|\m20[0-9]{2}\M",
                   "`by descent`": "by descent", "`by inheritance`": "by inheritance", "`sold to`": "sold to",
                   "`sold by`": "sold by", "`given to`": "given to", "`bequeathed`": "bequeathed", "`purchased`": "purchased",
                   "`through` (an agent)": r"\mthrough\M", "`by` + year (`by 1888`)": r"\mby 1[0-9]{3}\M", "`until`": r"\muntil\M",
                   "`possibly` or `probably`": r"\m(possibly|probably)\M", "`?` (uncertain)": r"\?", "`[` (bracketed note)": r"\[",
                   "`(dealer)` or `dealer`": r"\mdealer\M", "`Art Institute of Chicago` named": "art institute of chicago",
                   "ends with `…Art Institute of Chicago, YYYY.`": r"art institute of chicago[^;]*\m[0-9]{4}\.?\s*$"}
        table(["Marker (case-insensitive)", "Texts containing it", "of filled"],
              [[k, n := one(f"SELECT count(*) FROM raw.aic_artworks WHERE {prov} ~* %s", rx), pct(n, n_prov)] for k, rx in markers.items()])
        w("Ten samples (the first ten by md5 of the artwork id; cut at 300 characters):")
        w("")
        for i, t in q(f"SELECT doc ->> 'id', {prov} FROM raw.aic_artworks WHERE nullif(btrim({prov}), '') IS NOT NULL "
                      "ORDER BY md5(doc ->> 'id') LIMIT 10"):
            w(f"- artwork {i}: `{t[:300]}{'…' if len(t) > 300 else ''}`")
        w("")

        # 5. credit line
        lines = q("SELECT doc ->> 'credit_line' FROM raw.aic_artworks WHERE nullif(btrim(doc ->> 'credit_line'), '') IS NOT NULL")
        parsed = collections.Counter()
        unmatched, unparsed, modes = collections.Counter(), collections.Counter(), collections.Counter()
        for (line,) in lines:
            parties, um, modes_only, _ = parse_credit(line)
            parsed[bool(parties)] += 1
            modes.update(p[0] for p in parties)
            modes["purchase (mode only, no party)"] += len(modes_only)
            unmatched.update(um)
            if not parties:
                unparsed[line] += 1
        met_rate = one("SELECT count(DISTINCT q.artwork_id)::float / count(DISTINCT a.artwork_id) FROM core.artwork a "
                       "LEFT JOIN core.artwork_acquisition q USING (artwork_id) WHERE a.credit_line IS NOT NULL")
        w("## 5. Credit line against the Met parser's v0 rules")
        w("")
        w(f"`credit_line` filled: {len(lines):,} of {n_art:,} artworks ({pct(len(lines), n_art)}). "
          "v0 (`ingest/credit_line.py`, `parse_v0`, unchanged): split on `,` and `;`, then match each segment against "
          "`Gift of …`, `Bequest of …`, `Purchase…`, `… Fund`, `… Collection`.")
        w("")
        w(f"- **Parse rate if v0 were applied unchanged:** {parsed[True]:,} of {len(lines):,} credit lines yield at least one party "
          f"({pct(parsed[True], len(lines))}). For the Met it is {100 * met_rate:.2f}%.")
        w(f"- Segments v0 doesn't match: {sum(unmatched.values()):,} ({len(unmatched):,} distinct).")
        w("")
        table(["v0 mode", "Segments"], modes.most_common())
        w("The 15 most frequent segments v0 doesn't match:")
        w("")
        table(["Segment", "Count"], [[f"`{s}`", n] for s, n in unmatched.most_common(15)])
        w("The 10 most frequent credit lines with no party parsed:")
        w("")
        table(["Credit line", "Artworks"], [[f"`{s}`", n] for s, n in unparsed.most_common(10)])
        prefix = collections.Counter(" ".join(re.split(r"\s+", l.strip())[:3]) for (l,) in lines)
        w("First three words of the credit line, most frequent:")
        w("")
        table(["Prefix", "Artworks"], [[f"`{s}`", n] for s, n in prefix.most_common(12)])

        # 6. places, terms, styles, classifications
        w("## 6. Places, terms, styles, classifications")
        w("")
        w("Chicago links an artwork to its vocabulary with id arrays and parallel title arrays; the ids resolve in "
          "`raw.aic_category_terms`. Our schema has `core.term` (label, AAT URI, Wikidata URI) linked by `artwork_term` "
          "with `term_kind` `tag` or `classification`, and `core.place` as a parent chain.")
        w("")
        rows = []
        for ids, titles in [("classification_ids", "classification_titles"), ("style_ids", "style_titles"),
                            ("subject_ids", "subject_titles"), ("material_ids", "material_titles"),
                            ("technique_ids", "technique_titles"), ("category_ids", "category_titles"), ("alt_style_ids", None)]:
            r = c.execute(f"""
                SELECT count(*) FILTER (WHERE jsonb_array_length(doc -> '{ids}') > 0),
                       round(avg(jsonb_array_length(doc -> '{ids}')) FILTER (WHERE jsonb_array_length(doc -> '{ids}') > 0), 2)::float,
                       count(*) FILTER (WHERE jsonb_array_length(doc -> '{ids}') > 0
                                        AND {'true' if titles is None else f"jsonb_array_length(doc -> '{ids}') = jsonb_array_length(doc -> '{titles}')"})
                FROM raw.aic_artworks WHERE jsonb_typeof(doc -> '{ids}') = 'array'""").fetchone()
            res = c.execute(f"""
                SELECT count(*), count(t.doc), string_agg(DISTINCT t.doc ->> 'subtype', ', ')
                FROM raw.aic_artworks a, jsonb_array_elements_text(a.doc -> '{ids}') x
                LEFT JOIN raw.aic_category_terms t ON t.doc ->> 'id' = x""").fetchone()
            rows.append([f"`{ids}`", pct(r[0], n_art), r[1] or 0.0, "" if titles is None else pct(r[2], r[0]),
                         pct(res[1], res[0]), res[2] or ""])
        table(["Field", "Artworks with ≥ 1 id", "Mean ids (when filled)", "Titles array same length",
               "Ids resolving in category-terms", "Their subtypes"], rows)
        w("`raw.aic_category_terms` by subtype, with the share carrying an AAT id and a parent, and exact label overlap "
          "with the Met's `core.term` (case-insensitive):")
        w("")
        table(["subtype", "Terms", "With `aat_id`", "With `parent_id`", "Label equals a Met term"],
              q("""SELECT coalesce(t.doc ->> 'subtype', '(null)'), count(*)::int,
                          round(100.0 * count(*) FILTER (WHERE t.doc ->> 'aat_id' IS NOT NULL) / count(*), 2)::text || '%',
                          round(100.0 * count(*) FILTER (WHERE t.doc ->> 'parent_id' IS NOT NULL) / count(*), 2)::text || '%',
                          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM core.term m WHERE lower(m.label) = lower(t.doc ->> 'title')))::int
                   FROM raw.aic_category_terms t GROUP BY 1 ORDER BY 2 DESC"""))
        n_origin = one("SELECT count(*) FROM raw.aic_artworks WHERE nullif(doc ->> 'place_of_origin', '') IS NOT NULL")
        w(f"**Places.** `place_of_origin` is one string per artwork, filled for {n_origin:,} ({pct(n_origin, n_art)}), "
          f"{one('SELECT count(DISTINCT doc ->> %s) FROM raw.aic_artworks', 'place_of_origin'):,} distinct values. "
          "Artworks carry no place id; the `places` endpoint (not loaded, CC BY) is referenced by no artwork field. "
          f"`latitude` is filled for {(nl := one('SELECT count(*) FROM raw.aic_artworks WHERE jsonb_typeof(doc -> %s) = %s', 'latitude', 'number')):,} artworks; "
          f"{one('SELECT count(*) FROM raw.aic_artworks WHERE (doc ->> %s)::float BETWEEN 41.8 AND 42.0 AND (doc ->> %s)::float BETWEEN -87.7 AND -87.5', 'latitude', 'longitude'):,} "
          f"of them lie within 0.1° of the museum (41.88, −87.62). Exact matches of `place_of_origin` with a Met place name:")
        w("")
        table(["", "Distinct values", "Artworks"],
              [list(r) for r in q("""WITH o AS (SELECT doc ->> 'place_of_origin' v FROM raw.aic_artworks WHERE nullif(doc ->> 'place_of_origin', '') IS NOT NULL)
                   SELECT 'equals a Met place name (any level)', count(DISTINCT v)::int, count(*)::int FROM o WHERE v IN (SELECT name FROM core.place)
                   UNION ALL SELECT 'equals a Met country', count(DISTINCT v)::int, count(*)::int FROM o
                             WHERE v IN (SELECT name FROM core.place WHERE place_type = 'country')
                   UNION ALL SELECT 'matches no Met place name', count(DISTINCT v)::int, count(*)::int FROM o WHERE v NOT IN (SELECT name FROM core.place)""")])
        table(["`place_of_origin`", "Artworks"], q("SELECT doc ->> 'place_of_origin', count(*)::int FROM raw.aic_artworks "
                                                   "WHERE nullif(doc ->> 'place_of_origin', '') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 12"))

        # 7. titles
        w("## 7. Titles: language and packing")
        w("")
        met_pipe = one("SELECT count(*) FROM core.artwork WHERE title LIKE '%|%'")
        met_n = one("SELECT count(*) FROM core.artwork")
        tt = "doc ->> 'title'"
        scripts = {"CJK (kana or ideographs)": "[\u3040-\u30ff\u3400-\u9fff]", "Arabic": "[\u0600-\u06ff]",
                   "Cyrillic": "[\u0400-\u04ff]", "Hebrew": "[\u0590-\u05ff]", "Greek": "[\u0370-\u03ff]",
                   "any non-ASCII character": "[^\\x01-\\x7f]", "`|` (the Met's packing)": "\\|",
                   "parenthesised text, `…(…)`": "\\(.+\\)"}
        table(["In `title`", "Chicago artworks", "of all"],
              [[k, n := one(f"SELECT count(*) FROM raw.aic_artworks WHERE {tt} ~ %s", rx), pct(n, n_art)] for k, rx in scripts.items()])
        n_alt = one("SELECT count(*) FROM raw.aic_artworks WHERE jsonb_array_length(coalesce(nullif(doc -> 'alt_titles', 'null'), '[]')) > 0")
        w(f"- The Met packs several titles into one cell with `|`: {met_pipe:,} of {met_n:,} Met artworks ({pct(met_pipe, met_n)}).")
        w(f"- Chicago keeps one `title` and a separate `alt_titles` array, filled for {n_alt:,} artworks ({pct(n_alt, n_art)}); "
          f"max length {one('SELECT max(jsonb_array_length(doc -> %s)) FROM raw.aic_artworks WHERE jsonb_typeof(doc -> %s) = %s', 'alt_titles', 'alt_titles', 'array')}.")
        w("")
        w("`alt_titles` samples where `title` has CJK characters (first five by id):")
        w("")
        for i, t, a in q(f"SELECT doc ->> 'id', {tt}, doc -> 'alt_titles' FROM raw.aic_artworks WHERE {tt} ~ %s "
                         "AND jsonb_array_length(coalesce(nullif(doc -> 'alt_titles', 'null'), '[]')) > 0 ORDER BY (doc ->> 'id')::bigint LIMIT 5",
                         "[\u3040-\u30ff\u3400-\u9fff]"):
            w(f"- artwork {i}: title `{t}`; alt_titles `{json.dumps(a, ensure_ascii=False)[:200]}`")
        w("")
        w("`alt_titles` samples, any title (first five by id):")
        w("")
        for i, t, a in q(f"SELECT doc ->> 'id', {tt}, doc -> 'alt_titles' FROM raw.aic_artworks "
                         "WHERE jsonb_array_length(coalesce(nullif(doc -> 'alt_titles', 'null'), '[]')) > 0 ORDER BY (doc ->> 'id')::bigint LIMIT 5"):
            w(f"- artwork {i}: title `{t}`; alt_titles `{json.dumps(a, ensure_ascii=False)[:200]}`")
        w("")

        # 8. no home
        w("## 8. Chicago fields with no home in `core`")
        w("")
        w("A field has a home when a `core` column or table holds the same fact today. The homes below are for this "
          "profile only, not a mapping.")
        w("")
        for entity, keys in (("artworks", art_keys), ("agents", agent_keys)):
            home = HOME[entity]
            table([f"{entity}: field with a home", "core"], [[f"`{k}`", v] for k, v in home.items() if k in keys])
            rest = [k for k in keys if k not in home]
            grouped = {g: [k for k in ks if k in rest] for g, ks in GROUPS.items()}
            left = [k for k in rest if not any(k in ks for ks in grouped.values())]
            table([f"{entity}: no home, by what it describes", "Fields"],
                  [[g, ", ".join(f"`{k}`" for k in ks)] for g, ks in grouped.items() if ks] +
                  ([["(not grouped)", ", ".join(f"`{k}`" for k in left)]] if left else []))
        w("## References")
        w("")
        w("- Art Institute of Chicago, public API data dump: <https://github.com/art-institute-of-chicago/api-data>")
        w("- Art Institute of Chicago API documentation (fields, category terms): <https://api.artic.edu/docs>")
        w("- Getty ULAN: <https://www.getty.edu/research/tools/vocabularies/ulan/>")
        w("")
    OUT.write_text("\n".join(out) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
