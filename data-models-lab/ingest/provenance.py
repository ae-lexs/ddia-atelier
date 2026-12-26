"""Provenance text -> ordered ownership events (brief 05b, D7). Used by aic_to_core.py.

Rules, applied as written, never repaired:
  - the text is split on `;`; each non-empty segment is one event, seq 1, 2, ...;
  - owner_text is the segment, trimmed, always kept;
  - start_year and end_year are the smallest and largest four-digit years outside
    parentheses and brackets (inside them are life dates and notes), when any;
  - the event's candidate name is the segment's leading name: a leading transfer
    phrase ("sold to", "by descent to"...) removed, then the text before the first
    `,`, `(` or `[`. party_id is set only when that name equals exactly one existing
    party name; otherwise it stays NULL.
"""

import re

YEAR = re.compile(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)")
ASIDE = re.compile(r"\([^)]*\)|\[[^\]]*\]")
LEAD = re.compile(r"^(?:(?:possibly|probably|perhaps)\s+)?(?:sold to|sold by|given to|gift to|bequeathed to|by descent(?:,)? to|"
                  r"by inheritance to|inherited by|purchased by|bought by|acquired by|transferred to|consigned to|"
                  r"exchanged with|lent to|on loan to|returned to)\s+", re.IGNORECASE)
NAME_END = re.compile(r"[,(\[]")


def events(text):
    """[(seq, owner_text, start_year, end_year, candidate_name)] for one provenance text."""
    out = []
    for seg in (s.strip() for s in (text or "").split(";")):
        if not seg:
            continue
        years = [int(y) for y in YEAR.findall(ASIDE.sub(" ", seg))]
        name = NAME_END.split(LEAD.sub("", seg), 1)[0].strip(" .")
        out.append((len(out) + 1, seg, min(years) if years else None, max(years) if years else None, name or None))
    return out


def resolver(conn):
    """candidate name -> party_id, for names held by exactly one party."""
    ids = {}
    for name, pid, n in conn.execute("SELECT name, min(party_id::text), count(*) FROM core.party GROUP BY name"):
        if n == 1:
            ids[name] = pid
    return ids.get
