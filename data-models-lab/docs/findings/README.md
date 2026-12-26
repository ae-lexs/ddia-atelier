# Findings

One file per finding. Findings are append-only records, like ADRs: a later finding or a resolution line is added, and the original text is not rewritten. A finding's links are kept pointing at the current files; its wording stays as written.

## Index

| File | Date | Scope | What it found | Status | Resolved by |
|---|---|---|---|---|---|
| [`met-constituent-id-spike.md`](met-constituent-id-spike.md) | 2026-12-25 | `met` | The CSV's `Constituent ID` is the API's IDs concatenated with the last digit of the whole string dropped (290 of 290 matched objects), so it can't be used as an identity | resolved | migration [`002_profile_corrections.sql`](../../postgres/migrations/002_profile_corrections.sql): identity by ULAN, Wikidata, or name plus biography |
| [`mongo-design-vs-implementation.md`](mongo-design-vs-implementation.md) | 2026-12-25 | `mongo` | 14 differences between `docs/DOCUMENT-DESIGN.md` and the loaded collections | resolved | the design doc (9 corrected, 3 kept by decision, 1 added) and the loader (the title fix) |
| [`cross-model-consistency.md`](cross-model-consistency.md) | 2026-12-25 | cross-model | 10 setup differences between the three stores that weren't part of the model being tested (layout, harnesses, Q4 indexes, cache sizes, untimed steps) | resolved | items 1–6 in layout and docs; items 7–10 by migration [`003_fairness_indexes.sql`](../../postgres/migrations/003_fairness_indexes.sql), the memory budget in `docker-compose.yml`, and a rerun |
| [`postgres-sql-pgq.md`](postgres-sql-pgq.md) | 2026-12-25 | `postgres` | SQL/PGQ (`CREATE PROPERTY GRAPH`, `GRAPH_TABLE`) is not in Postgres 19.0: reverted before release | open (until a Postgres release ships it) | recorded as risk 10 in [ADR-001](../../adr/ADR-001-data-model-selection.md) |
| [`postgres-q3-depth-explain.md`](postgres-q3-depth-explain.md) | 2026-12-25 | `postgres` | `EXPLAIN (ANALYZE, BUFFERS)` of the three-hop sweep: per-entity index probes and a HashAggregate spill (597 temp blocks, 5 batches) at `work_mem` 4 MB | resolved: at `work_mem` 64 MB the spill is gone and the two-to-three-hop growth stays 9.1–11.8× (control 10.8×), so the spill explains none of it | the follow-up in the finding; ADR-001 changelog |
| [`aic-profile-vs-schema.md`](aic-profile-vs-schema.md) | 2026-12-26 | `aic` | Chicago against `core`: 1 agent in 17,047 has a ULAN id and none a Wikidata id, so identity is by name (2,699–4,846 matches); `places` is CC BY, not CC0; v0 parses 84.54% of credit lines; provenance is `;`-segmented in 96%; five vocabularies against two `term_kind`s; 74 of 100 artwork fields have no home | resolved | brief 05b's decisions (D1–D7), as policy in [ADR-002](../../adr/ADR-002-schema-evolution.md) |
| [`aic-ingest-decisions.md`](aic-ingest-decisions.md) | 2026-12-26 | `aic` | Brief 05b's rules applied: 2,696 name-and-dates merges (bracket to 4,846); provenance 38.05% resolved, 16.7% excluding the museum itself; 649 origin names equal a Met place; 371 labels under several kinds, 508 Met/Chicago labels differ only in case | resolved; its defects open in [`backlog.md`](../backlog.md) | [ADR-002](../../adr/ADR-002-schema-evolution.md) (decisions 2, 4 and 5; residual risks 1–4) |
| [`lab-structure-audit.md`](lab-structure-audit.md) | 2026-12-25 | `lab` | The lab's names disagreed by role (projection code in `ingest/`, three reports with unrelated names, `q1c`/`q6c` letter suffixes) and six would collide with Chicago | resolved | the naming scheme, commit ba4290a, applied as this index's rule |

`docs/backlog.md` (planned schema changes) used to sit here. It lists work to do, not something found, so it moved up to `docs/`.

## Naming a new finding

`<scope>-<topic>.md`, in kebab case. The scope is one token:

| Scope | When | Example |
|---|---|---|
| `met`, `aic` | about one source (the `core.source.source_id` values) | `met-constituent-id-spike.md` |
| `postgres`, `mongo`, `neo4j` | about one store (the harness's store names) | `postgres-sql-pgq.md` |
| `cross-model` | a comparison across stores or models | `cross-model-consistency.md` |
| `lab` | about the lab itself: layout, harness, method | `lab-structure-audit.md` |

The `lab` scope is not in the original brief's rule. It was added because the structure audit is about none of the sources or stores.

Add a row to the index above in the same commit as the finding.

## References

- Michael Nygard, "Documenting Architecture Decisions" (2011), the append-only record convention borrowed here from ADRs. <https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions>

## Changelog

- **2026-12-26**: `aic-profile-vs-schema.md` and `aic-ingest-decisions.md` resolved by ADR-002.
- **2026-12-26**: `aic-ingest-decisions.md` added.
- **2026-12-26**: `aic-profile-vs-schema.md` added.
- **2026-12-25**: `postgres-q3-depth-explain.md` resolved by the `work_mem` 64 MB follow-up.
- **2026-12-25**: `postgres-q3-depth-explain.md` added.
- **2026-12-25**: Created with the naming scheme: five findings renamed to `<scope>-<topic>.md`, `backlog.md` moved to `docs/`.
