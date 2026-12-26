# PROJECTION: `core.*` → `core.artwork_doc`, the JSONB read model

The page's read model inside Postgres (ADR-001's decision): one `jsonb` document per artwork, the same shape as the Mongo `artworks` document. The table comes from migration [`005_artwork_doc.sql`](../postgres/migrations/005_artwork_doc.sql), and [`core_to_artwork_doc.sql`](../projection/core_to_artwork_doc.sql) builds it from Q1b's assembly (`make project-artwork_doc`, output in `logs/project-artwork_doc.log`). Nothing else writes it. The rename that keeps it in step is [`q6_rename_with_doc.sql`](../queries/postgres/q6_rename_with_doc.sql).

## Build

The table is truncated and rebuilt in one transaction, with every place's path computed once in a temporary table first.

| Run | INSERT of 504,013 documents | Note |
|---|---|---|
| First build (absorption test) | 46.1 s | |
| Rerun before P4 | 57.9 s | |
| Clean volumes (the structure change's verification) | 39.7 s | `make reset`, then `migrate`, `ingest`, `project` |

## Size

| | |
|---|---|
| Documents | 504,013 |
| Table, with TOAST | 753 MB |
| Heap | 747 MB |
| Indexes (primary key and the GIN index on `doc -> 'acquisition'`, `jsonb_path_ops`) | 30 MB |
| Average document, stored | 1,423 B |
| Average document, as text | 1,402 B |

## Check

`projection/check_artwork_doc.py` compares about 5,000 documents with Mongo's `artworks`: a 1 % block sample, plus the anchor (object 45434) and the largest document (object 385517). Each pair is compared field by field. Every run so far found no difference:

| Run | Compared | Differ |
|---|---|---|
| First build | 5,065 | 0 |
| Rerun before P4 | 5,020 | 0 |
| Clean volumes | 5,110 | 0 |

## References

- PostgreSQL 19 documentation, "JSON Types" (`jsonb`, GIN `jsonb_path_ops`). <https://www.postgresql.org/docs/19/datatype-json.html>
- PostgreSQL 19 documentation, "TOAST". <https://www.postgresql.org/docs/19/storage-toast.html>

## Changelog

- **2026-12-25**: First version, from the three builds so far.
