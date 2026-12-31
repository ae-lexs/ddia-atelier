"""Credit line -> acquisition parties. Every source uses the same parser (brief 05b, D3).

parse(line) -> (parties, unmatched segments, mode-only segments, trailing year), where
parties is [(mode, party_kind, name)] in order. VERSION is stored in
artwork_acquisition.parser_version.

  v0-regex  split on `,` and `;`; match each segment against RULES_V0. Kept so the
            profiles and the v0/v1 comparison stay reproducible.
  v1        v0 plus Chicago's patterns: "... Endowment" (a fund), "purchased with
            funds provided by X" (X the party, case-insensitive), and no split at
            a comma that comes before "Inc." or "Jr.".
  v2        v1 plus one rule, tried last: "... Fund, Inc." with text after it is that fund.
"""

import re
import unicodedata

VERSION = "v2"
YEAR_SEGMENT = re.compile(r"^\d{4}(?:[–-]\d{2,4})?$")
TRAILING_YEAR = re.compile(r"(\d{4})\s*$")
RULES_V0 = [  # (mode, party_kind, pattern on one segment; group 1 = party name, if any)
    ("gift", "person", re.compile(r"^Gift of (.+)$")),
    ("bequest", "person", re.compile(r"^Bequest of (.+)$")),
    ("purchase", None, re.compile(r"^Purchase\b")),
    ("fund", "fund", re.compile(r"^(.+ Fund)$")),
    ("collection", "collection", re.compile(r"^(.+ Collection)$")),
]
RULES_V1 = [
    ("purchase", "person", re.compile(r"^purchased with funds provided by (.+)$", re.IGNORECASE)),
    *RULES_V0,
    ("fund", "fund", re.compile(r"^(.+ Endowment)$")),
]
RULES_V2 = [
    *RULES_V1,
    ("fund", "fund", re.compile(r"^(.+ Fund, Inc\.)(?:\s.*)?$")),
]
SPLIT_V0 = re.compile(r"[,;]")
SPLIT_V1 = re.compile(r";|,(?!\s*(?:Inc|Jr)\.)")


def norm(v):
    return " ".join(unicodedata.normalize("NFC", v).split())


def _parse(line, split, rules):
    parties, unmatched, modes_only = [], [], []
    for seg in (s.strip() for s in split.split(line)):
        if not seg or YEAR_SEGMENT.match(seg):
            continue
        for mode, kind, rx in rules:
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


def parse_v0(line):
    return _parse(line, SPLIT_V0, RULES_V0)


def parse_v1(line):
    return _parse(line, SPLIT_V1, RULES_V1)


def parse_v2(line):
    return _parse(line, SPLIT_V1, RULES_V2)


# Every version, oldest first, for check_credit.py. `parse` is the one the ingest applies.
VERSIONS = {"v0-regex": parse_v0, "v1": parse_v1, "v2": parse_v2}
parse = VERSIONS[VERSION]
