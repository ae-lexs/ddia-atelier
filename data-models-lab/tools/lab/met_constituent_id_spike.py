"""Spike: compare the CSV's Constituent ID with the Met API's constituents.

A one-off check, not a loader. It fetches a fixed random sample of 300 objects
that have at least 2 artists in the CSV, plus one object per artist name for
the two single-artist IDs that cover many people (16160 and 1140), from
/public/collection/v1/objects/{id}. Responses are cached in
data/raw/met-api-spike.json; a rerun fetches only objects whose last answer was
not HTTP 200, at 1 request per second, pausing 60 s after a 403 (the API started
answering 403 after 82 requests at 10 per second). Writes
docs/findings/met-constituent-id-spike.md.
"""

import collections
import html
import json
import pathlib
import random
import time
import unicodedata
import urllib.error
import urllib.request

import psycopg

API = "https://collectionapi.metmuseum.org/public/collection/v1/objects/{}"
CACHE = pathlib.Path("data/raw/met-api-spike.json")
OUT = pathlib.Path("docs/findings/met-constituent-id-spike.md")
SEED, N = 20261225, 300
CONFLICT_IDS = ("16160", "1140")
PER_ID = 10


def norm(s):
    return " ".join(unicodedata.normalize("NFC", html.unescape(s or "")).split()).casefold()


def fetch(oid, cache):
    if oid in cache and cache[oid]["status"] == 200:
        return cache[oid]
    req = urllib.request.Request(API.format(oid), headers={"User-Agent": "data-models-lab/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
        cache[oid] = {"status": 200, "constituents": d.get("constituents")}
    except urllib.error.HTTPError as e:
        cache[oid] = {"status": e.code, "constituents": None}
        if e.code == 403:
            time.sleep(60)
    time.sleep(1)
    return cache[oid]


def align(csv_names, cons):
    """API constituents in CSV order, matched by name (API names carry a role prefix); None if not one-to-one."""
    out, used = [], set()
    for n in csv_names:
        hits = [i for i, x in enumerate(cons) if i not in used and norm(html.unescape(x["name"])).endswith(norm(n))]
        if len(hits) != 1:
            return None
        used.add(hits[0])
        out.append(cons[hits[0]])
    return out


def main():
    with psycopg.connect() as c:
        multi = c.execute(
            "SELECT object_id, constituent_id, artist_display_name, artist_ulan_url FROM raw.met_objects "
            "WHERE artist_display_name LIKE '%|%' AND constituent_id <> '' ORDER BY load_row").fetchall()
        conflict = c.execute(
            "SELECT DISTINCT ON (constituent_id, artist_display_name) object_id, constituent_id, artist_display_name, artist_ulan_url "
            "FROM raw.met_objects WHERE constituent_id = ANY(%s) AND artist_display_name NOT LIKE '%%|%%' "
            "ORDER BY constituent_id, artist_display_name, load_row", (list(CONFLICT_IDS),)).fetchall()
    sample = sorted(random.Random(SEED).sample(multi, N), key=lambda r: int(r[0]))
    by_id = collections.defaultdict(list)
    for r in conflict:
        by_id[r[1]].append(r)
    picks = [r for cid in CONFLICT_IDS for r in sorted(by_id[cid], key=lambda r: int(r[0]))[:PER_ID]]

    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    for oid, *_ in sample + picks:
        fetch(oid, cache)
    CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False))

    out = []
    w = out.append
    # --- the 300 multi-artist objects
    ok = [r for r in sample if cache[r[0]]["status"] == 200 and cache[r[0]]["constituents"]]
    no_cons = [r for r in sample if cache[r[0]]["status"] == 200 and not cache[r[0]]["constituents"]]
    failed = [r for r in sample if cache[r[0]]["status"] != 200]
    same_count = concat = concat5 = aligned = drop_last = drop_last_api = 0
    api_names = collections.defaultdict(set)   # API constituentID -> normalized CSV names at the same position
    api_ulans = collections.defaultdict(set)
    csv_piece = collections.Counter()          # how the API ID compares with its 5-digit prefix
    rows = []
    for oid, cid, names, ulans in ok:
        cons = cache[oid]["constituents"]
        ids = [str(x["constituentID"]) for x in cons]
        csv_names = names.split("|")
        csv_ulans = ulans.split("|") if ulans else []
        same_count += len(cons) == len(csv_names)
        concat += "".join(ids) == cid
        c5 = "".join(i[:5] for i in ids) == cid
        concat5 += c5
        drop_last_api += "".join(ids)[:-1] == cid
        al = align(csv_names, cons) if len(cons) == len(csv_names) else None
        if al:
            aligned += 1
            drop_last += "".join(str(x["constituentID"]) for x in al)[:-1] == cid
        for i in ids:
            csv_piece["6+ digits" if len(i) > 5 else "5 or fewer digits"] += 1
        if al:
            for n, x in zip(csv_names, al):
                api_names[str(x["constituentID"])].add(norm(n))
                if x.get("constituentULAN_URL"):
                    api_ulans[str(x["constituentID"])].add(x["constituentULAN_URL"])
        if len(rows) < 10:
            rows.append((oid, cid, "".join(ids), " · ".join(f"{i} {html.unescape(x['name'])}" for i, x in zip(ids, cons))))
    multi_name_ids = {k: v for k, v in api_names.items() if len(v) > 1}
    multi_ulan_ids = {k: v for k, v in api_ulans.items() if len(v) > 1}

    w("# Spike: the Met's Constituent ID, CSV against API")
    w("")
    w("Generated by `tools/lab/met_constituent_id_spike.py` (run once; responses cached in `data/raw/met-api-spike.json`, git-ignored). "
      f"Sample: {N} objects drawn with seed {SEED} from the {len(multi):,} CSV rows whose `Artist Display Name` has more than one value "
      f"and whose `Constituent ID` is filled, plus up to {PER_ID} objects per artist name for the single-artist IDs {', '.join(CONFLICT_IDS)}. "
      f"Objects: {len(sample) + len(picks)}. The first pass ran at about 10 requests per second and the API answered HTTP 403 from request 83 on; "
      "the failed objects were fetched again at 1 request per second, pausing 60 s after any 403, until every object had answered HTTP 200 "
      f"({sum(1 for v in cache.values() if v['status'] == 200)} of {len(cache)} now). Source: `{API.format('{id}')}`. The full API was not fetched.")
    w("")
    w("## Summary")
    w("")
    w(f"1. **Are the API IDs one per person?** Of {len(api_names)} distinct API IDs in the name-matched sample, {len(multi_name_ids)} "
      f"is paired with more than one CSV name ({'; '.join(f'{k}: ' + ' / '.join(sorted(v)) for k, v in sorted(multi_name_ids.items()))}), "
      f"and {len(multi_ulan_ids)} carries more than one ULAN URL (section 2).")
    w(f"2. **Is the CSV string the API IDs concatenated?** Concatenated as they are: {concat} of {len(ok)}. Concatenated in CSV order "
      f"with the last digit of the whole string dropped: {drop_last} of the {aligned} objects whose constituents match the CSV names by name (section 1).")
    w(f"3. **Are 16160 and 1140 wrong in the API too?** No: in the API each of their objects has its own constituent ID, and every one of "
      "those IDs is the CSV value plus one more digit (section 3).")
    w("")
    w("## 1. Multi-artist objects")
    w("")
    w(f"- Fetched: {len(sample)}; HTTP 200 with constituents: {len(ok)}; HTTP 200 without constituents: {len(no_cons)}; "
      f"other status: {len(failed)} ({', '.join(sorted({str(cache[r[0]]['status']) for r in failed})) or 'none'})")
    w(f"- API constituent count equals the CSV's number of artist names: {same_count} of {len(ok)}")
    w(f"- CSV `Constituent ID` equals the API IDs concatenated in order: {concat} of {len(ok)}")
    w(f"- CSV `Constituent ID` equals the API IDs concatenated, each cut to its first 5 digits: {concat5} of {len(ok)}")
    w(f"- CSV `Constituent ID` equals the API IDs concatenated in API order with the last digit dropped: {drop_last_api} of {len(ok)}")
    w(f"- Objects whose API constituents match the CSV names one-to-one by name (API name ends with the CSV name): {aligned} of {len(ok)}")
    w(f"- Of those, CSV `Constituent ID` equals the API IDs concatenated **in CSV order** with the last digit dropped: {drop_last} of {aligned}")
    w(f"- API IDs seen: {sum(csv_piece.values())}, of which {csv_piece['6+ digits']} have 6 or more digits")
    w("")
    w("First 10 objects:")
    w("")
    w("| Object ID | CSV `Constituent ID` | API IDs concatenated | API constituents |")
    w("|---|---|---|---|")
    for r in rows:
        w("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
    w("")
    w("## 2. Are the API IDs one per person?")
    w("")
    w(f"Over the objects matched by name, each API ID is paired with its CSV name. "
      f"Distinct API IDs: {len(api_names)}. API IDs paired with more than one distinct CSV name: {len(multi_name_ids)}. "
      f"API IDs with more than one ULAN URL in the API: {len(multi_ulan_ids)}.")
    w("")
    for k, v in sorted(multi_name_ids.items())[:10]:
        w(f"- API ID {k}: {' ; '.join(sorted(v))}")
    if multi_name_ids:
        w("")
    w("## 3. The single-artist IDs that cover many people")
    w("")
    for cid in CONFLICT_IDS:
        got = [r for r in picks if r[1] == cid]
        w(f"### CSV `Constituent ID` {cid}: {len(by_id[cid])} distinct artist names in single-artist rows, {len(got)} fetched")
        w("")
        w("| Object ID | CSV name | CSV ULAN | API constituents (ID, name, ULAN) |")
        w("|---|---|---|---|")
        api_ids = set()
        for oid, _, name, ulan in got:
            cons = cache[oid]["constituents"] or []
            api_ids |= {str(x["constituentID"]) for x in cons}
            api = " · ".join(f"{x['constituentID']} {html.unescape(x['name'])} {x.get('constituentULAN_URL') or ''}".strip() for x in cons) or f"(none, HTTP {cache[oid]['status']})"
            w(f"| {oid} | {name} | {ulan or ''} | {api} |")
        w("")
        single = [(r, cache[r[0]]["constituents"]) for r in got if cache[r[0]]["constituents"] and len(cache[r[0]]["constituents"]) == 1]
        w(f"Distinct API constituent IDs across these {len(got)} objects: {len(api_ids)} ({', '.join(sorted(api_ids, key=int))}). "
          f"Those starting with `{cid}`: {sum(i.startswith(cid) for i in api_ids)}. "
          f"Objects with one API constituent whose ID with its last digit dropped equals `{cid}`: "
          f"{sum(str(c[0]['constituentID'])[:-1] == cid for _, c in single)} of {len(single)}.")
        w("")
    w("## 4. `constituent_source_id` for the Met")
    w("")
    w("Left empty in v1 (decision A.4). The CSV's `Constituent ID` cannot serve as the Met's source key: in this sample it is the API IDs "
      "concatenated with the last digit dropped (sections 1 and 3). A single-artist value is therefore the ID's prefix shared by up to ten "
      "people (16160 → 161600–161609), and a multi-artist value has no delimiter and loses its last digit, so the IDs cannot be recovered "
      "from the CSV alone. The API's IDs could be the key, but fetching them for every object is out of scope (decision A.1). "
      "Constituent identity in v1 comes from the anonymous label, then ULAN, then Wikidata, then normalized name and bio (decisions A.2, A.3).")
    w("")
    w("## References")
    w("")
    w("- The Met Collection API: <https://metmuseum.github.io/>")
    w("- The Met Open Access CSV: <https://github.com/metmuseum/openaccess>")
    w("")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out))
    print(f"wrote {OUT}; requests cached: {len(cache)}")


if __name__ == "__main__":
    main()
