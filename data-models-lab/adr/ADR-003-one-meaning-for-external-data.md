# ADR-003: Other organizations' data gets its meaning in one parser, and what the parser can't read is marked

- **Status:** Accepted
- **Date:** 2026-12-31
- **Evidence:** [`EVOLUTION-LEDGER.md`](../reports/EVOLUTION-LEDGER.md), [`REPARSE-credit.md`](../reports/REPARSE-credit.md), [`REPARSE-credit-v2.md`](../reports/REPARSE-credit-v2.md), [`INGEST-met.md`](../reports/INGEST-met.md), [`INGEST-aic.md`](../reports/INGEST-aic.md), [`runs/rollback-20261231/`](../runs/rollback-20261231/)
- **Environment:** the [README baseline](../README.md#environment-and-baseline), no differences.

## 1. Decision

Data takes one path: **source → raw → parser → core → projections.** [ADR-001](ADR-001-data-model-selection.md) makes `core` the system of record. [ADR-002](ADR-002-schema-evolution.md) says how `core`, `raw` and the projections change. This ADR says how somebody else's data gets a meaning on the way in.

1. **The parser translates into our own model, `core`, never into a store's shape.** The projections give each store its shape, from `core`.
2. **All translation of a field happens in one place, shared by every source.** A source's peculiarity becomes a rule in that place, not a second parser.
   - **Known exception: the title split.** Its rule is written twice, in migration 004 and in the Met's ingest ([backlog](../docs/backlog.md)).
3. **A new parser version is compared with every earlier one, on every record of every source, before it's applied.** This extends ADR-002, decision 4, which asks for a diff over every source and doesn't say against which versions. `make check-credit` does it for credit lines, and `make reparse-credit` refuses to apply if it fails.
4. **What the parser can't understand is saved and marked. Decided, not built.** Save the record, and mark the part "not understood", with its text and the parser version. Never drop it silently, and never reject the whole record for it. Three cases stay apart:

   | Case | What we store | Today |
   |---|---|---|
   | The source has no value | Nothing: `NULL`, or no key | Built |
   | The source has a value, and we have no place for it | The value, in `artwork.extra` (ADR-002, decision 2) | Built, for Chicago |
   | The source has a value, and we couldn't understand it | The text and the parser version, marked "not understood" | **Not built.** The parser returns the unmatched pieces; the ingest counts them for its report and discards them |

   - **Who reviews the marks:** whoever owns the parser, grouped by text, the most common first.
   - **No donor and no mark means the text names nobody.** So a piece such as `Purchase`, which is understood and names no one, needs no mark of its own. This holds only if a rule returns whatever text it doesn't use, and two rules don't yet (section 8, risk 2).

5. **Rolling back a parser means reparsing from the text we kept.** The parsed rows are derived, so they can be replaced. That is why the three steps of [evolution-lab's ADR-001](../../evolution-lab/adr/ADR-001-new-field-in-three-steps.md) aren't needed here. They would be needed:
   - **if the original weren't kept,** because then the parsed value would be the only record of what the source said;
   - **if someone outside read the parsed rows,** because we couldn't replace their copy or know when they had stopped using the old meaning.

   **The check blocks going forward, never going back.** A rollback prints the known losses of the version it returns to, and applies: `make rollback-credit TO=v1`. It was rehearsed, there and back (section 5). `make reparse-credit` still refuses a version that fails the check. After a rollback, two things are still on the version it left:
   - **the copies,** until `make project`;
   - **new ingests,** until `VERSION` changes in `ingest/credit_line.py`.

## 2. Problem

The Met delivers a CSV and Chicago delivers JSON. Neither asks us before changing its format, and neither explains its conventions. The same kind of fact arrives in different forms:

- **Two values in one cell.** The Met packs an original and an English title into one field, joined by `|`.
- **A sentence instead of fields.** A credit line names donors, funds and years in free text, and each museum has its own phrases.
- **Fields we never asked for.** Chicago sends many that no question here reads.

If each reader works this out alone, one record gets several meanings. The question is where the meaning is decided, and what happens when it can't be.

## 3. Theoretical grounding

- **The data has two meanings, and only one is ours.** The source's text is a fact about what the source said. The parsed party is our reading of it. A reading can be wrong and replaced; the text can't be recovered if it's lost.
- **A parser is a function of the text and its version.** The same text and the same version give the same rows, so a rollback is a new run (decision 5), and two versions can be compared on every record without storing both (decision 3).
- **A parser is partial.** Some inputs have no output. Returning nothing for them makes "I couldn't read it" look like "there was nothing". Decision 4 makes the difference part of the result.
- **Why every earlier version, when evolution-lab doesn't do that?** That ADR rejects checking a release against every earlier *reader*, since old readers can't read the final form by design. Here nobody runs an old parser on new output. Every version reads the same kept text, so all of them can be compared. Comparing with the last one only would hide an old loss: Chicago's four open losses don't show between v1 and v2, only against v0.

## 4. Genealogy

- **Anticorruption layer (Evans, 2003, ch. 14).** When the other system's model isn't ours to change, the downstream side builds an isolating layer that offers the upstream's functionality in terms of its own model, and translates between the two. The parser is that layer, in one direction only: nothing goes back to the museums.
  - Evans describes the alternative too, the *conformist*, who adopts the upstream model. With two sources there would be two models to conform to.
- **Data on the outside and on the inside (Helland, 2005).** Outside data is immutable, and its interpretation should be unambiguous and unchanging. Inside data belongs to the service. `raw` is the outside data, kept as delivered; `core` is the inside.
  - Helland describes *partial shredding*: what fits the known schema goes into relational form, and the rest is kept whole. That is `artwork.extra`.
  - **Where it doesn't fit:** Helland asks the sender for stable data. A credit line carries no version and no definition, so here the receiver has to supply the interpretation, and version it.

## 5. Evidence

**The title split: a rule that isn't in one place.**

- Migration 004 split 9,579 Met titles, and the rule is written twice, in the migration and in the ingest, with nothing tying them together. They agreed when checked ([ledger](../reports/EVOLUTION-LEDGER.md), change 1).
- The rule splits at the first `|` only. 447 display titles still hold a `|`, and nothing marks them\*.

**The credit-line parser: a total that didn't move.**

- **v1 lost a party in 8 artworks,** 3 in the Met and 5 in Chicago ([ledger](../reports/EVOLUTION-LEDGER.md), change 6).
- **The Met's total didn't show it.** 447,013 credit lines had a party before and after ([`REPARSE-credit.md`](../reports/REPARSE-credit.md), section 1). Two artworks lost their only party (482551 and 489009), and two gained their first (436607 and 438780). The third loss, 11969, kept another party.
- **Chicago's losses weren't looked for.** Its total rose by more than ten thousand lines, and the report listed the Met's changes only.
- **The comparison on every record finds all 8,** and v2 fixes 4 with no loss against v1 ([`REPARSE-credit-v2.md`](../reports/REPARSE-credit-v2.md)).

**What is discarded today.**

- Under v1 the ingest counted 177,476 unmatched pieces for the Met ([`INGEST-met.md`](../reports/INGEST-met.md), section 2) and 29,216 for Chicago ([`INGEST-aic.md`](../reports/INGEST-aic.md), section 6). None is stored as such.
- **Most of these artworks look complete.** 70,828 Met artworks and 9,239 in Chicago have at least one party and at least one piece v2 couldn't read\*. A reader of `core` sees the party, and no sign of the rest.
- **Unmatched doesn't mean wrong.** The Met's most frequent pieces are `Distinguished Research Curator` and `Greek and Roman Art`: a job title and a department, not donors.

**Chicago's extra fields: the second case works.** 79 fields that no question reads are kept in `artwork.extra`, for all 140,380 artworks, at 2,105 bytes each on average ([`INGEST-aic.md`](../reports/INGEST-aic.md)). No artwork was rejected for having them.

**The way back, rehearsed on the loaded data** ([`runs/rollback-20261231/`](../runs/rollback-20261231/)): from v2 to v1, and forward to v2 again.

- **On v1, exactly 4 artworks changed,** in `core` and in `artwork_doc`: the 4 that v2 had fixed.
- **Back on v2, everything was identical to the start:** parties, acquisitions, provenance owners and `artwork_doc`, by the md5 of every row in order.
- **How long it took,** one run on this laptop:

  | | Parser rows | `artwork_doc` rebuild | Total |
  |---|---|---|---|
  | Back to v1 | 31 s | 142 s | 173 s |
  | Forward to v2 | 30 s | 118 s | 148 s |

- **Not rehearsed:** MongoDB and Neo4j weren't rebuilt. They stayed on v2 throughout.

\* Counted for this ADR on 2026-12-31, with read-only queries over the loaded data. No `make` target prints it.

## 6. Trade-offs: who pays

| Choice | Who pays | What |
|---|---|---|
| One parser for every source | Whoever adds a source | Their new rule can change the other sources' rows, so they answer for those too. v1 was written for Chicago and changed 731 Met artworks |
| Comparing with every earlier version | Whoever writes a version | Sorting the differences into repairs and losses, by hand. Every old version has to stay runnable |
| Marking what isn't understood | **Whoever owns the parser, who reviews the marks** | At today's counts, about 13,600 different texts, many of them not donors\*. Grouped by text and read from the most common down, the first ones cover the most artworks |
| | Whoever queries `core` | One more state to handle: "no donor" and "a donor we couldn't read" need different answers |
| | The database | A row per piece: about 207,000 at today's counts\* |
| Keeping the original | The database | The credit line is stored in `raw`, in `core` and in the copies |
| Rolling back by reparsing | Whoever runs it | A reparse and a rebuild of every projection, most of it the rebuild (section 5). Until it ends, the copies show the version it left |

Readers gain the most: one meaning, and an honest gap where there isn't one.

## 7. Alternatives considered

| Alternative | Why not |
|---|---|
| **Reject the record** when a part can't be read | At today's counts it would keep out 122,888 Met artworks and 19,247 of Chicago's\*, for one piece of one field, along with everything else in the record |
| **Leave gaps unmarked,** as today | The cheapest, and what the lab runs. A reader can't tell a complete credit line from a partial one, and a lost party looks like one that never existed |
| **Each reader parses the raw data** | Every reader would need every rule and every fix. A correction like v2 would have to reach all of them, and until then they'd disagree |
| **Parse straight into each store** | Three translations of each source, one per store. The stores would agree only if three parsers did. Today parsing is decided once, in `core`, and the stores are copies of it ([design index](../docs/README.md)) |

## 8. Residual risk

1. **Decision 4 isn't built.** Unmatched pieces are still discarded. Where the marks live, and whether they reach the projections, isn't decided.
2. **Two rules ignore text without returning it,** so a mark wouldn't show it. Both are in the [backlog](../docs/backlog.md) for the v3.
   - **`Fund, Inc.` (v2)** drops what follows. In Met 11969 that is Mrs. Frederick A. Stoughton.
   - **`Purchase` (since v0)** drops the rest of its piece, in 2,101 Met artworks and 31 of Chicago's\*. Most name nobody (`Purchase by subscription`, 2,059), but some do: `Purchase George White Thorne Bequest` (21) has no donor and would have no mark.
3. **A rollback doesn't change the version new ingests use.** Someone has to edit `VERSION` too. Until then, an ingest brings the newer version back for its source, and nothing warns about it.
4. **The title rule is an exception to decision 2,** and its 447 leftovers aren't marked (section 5).
5. **Only the credit-line parser is versioned and compared.** The provenance parser has no version column (ADR-002, residual risk 1), and the title rule has no version.
6. **The check sees lost names, not wrong ones.** A new name that contains the old one passes, even if it swallowed a year or a stray word. Marks won't help: the parser believes it understood. Two examples are in the [backlog](../docs/backlog.md).
7. **A source can change what it means without changing its format.** Nothing here would notice. evolution-lab found a case ([finding](../../evolution-lab/docs/findings/source-extra-has-two-meanings.md)).

## References

- Eric Evans. *Domain-Driven Design: Tackling Complexity in the Heart of Software*. Addison-Wesley, 2003. Ch. 14, "Maintaining Model Integrity". <https://www.informit.com/store/domain-driven-design-tackling-complexity-in-the-heart-of-software-9780321125217>
- Eric Evans. *Domain-Driven Design Reference*. 2015. "Conformist" and "Anticorruption Layer": the author's own summary of the patterns, and the text checked for section 4. <https://domainlanguage.com/wp-content/uploads/2016/05/DDD_Reference_2015-03.pdf>
- Pat Helland. "Data on the Outside versus Data on the Inside." *CIDR 2005*. <https://www.cidrdb.org/cidr2005/papers/P12.pdf>

## Changelog

- **2026-12-31**: Decision 5 is built (`make rollback-credit`) and rehearsed: to v1 in 173 s and forward to v2 in 148 s, `artwork_doc` included, with an identical fingerprint. Risk 3 is now what a rollback leaves behind.
- **2026-12-31**: Accepted, with edits: the parser's owner reviews the marks, and no donor and no mark means the text names nobody; the check never blocks a rollback (not built); the title split is a known exception to decision 2. Risk 2 added: two rules ignore text.
- **2026-12-31**: Proposed.
