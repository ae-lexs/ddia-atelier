# DDIA Atelier

Hands-on experiments with ideas from data-intensive systems, each run in a Docker-only workspace (nothing installed on the host except Docker).

## Projects

| Project | Question | Status |
|---|---|---|
| [`snowset-lab/`](snowset-lab/) | Do the COST argument (McSherry 2015) and "Big Data Is Dead" (Tigani 2023) hold on Snowflake's Snowset query trace? | Phase 1 (DuckDB): [Session 1 findings](snowset-lab/docs/findings/snowset-session-1.md) |
| [`metastable-lab/`](metastable-lab/) | Can a metastable failure (Huang et al., OSDI '22) be reproduced in a small cached service, measured, and then removed one mitigation at a time? | Sessions 1–4 done (trigger and mitigation runs archived); [ADR-001](metastable-lab/adr/ADR-001-overload-protection.md), concept map and four lectures in [`docs/`](metastable-lab/docs/) |
| [`data-models-lab/`](data-models-lab/) | What does each data model (relational in Postgres, document in MongoDB, property graph in Neo4j) make easy, painful or impossible to express for one domain, museum collections, and what does a schema change cost in each? | Sessions 1–4 done: the Met loaded into all three models, each designed by its own method ([design docs](data-models-lab/docs/README.md)), and six questions measured in all three stores under one protocol ([results](data-models-lab/README.md#results-across-models)); [ADR-001](data-models-lab/adr/ADR-001-data-model-selection.md) chooses Postgres alone, with a graph projection only on a measured trigger. Phase 2 done: Chicago added to every store by seven measured changes ([evolution ledger](data-models-lab/reports/EVOLUTION-LEDGER.md)); [ADR-002](data-models-lab/adr/ADR-002-schema-evolution.md) sets how the schema evolves |

Each project folder is self-contained, with its own README and Makefile, and runs on Docker or Docker Compose.

## References

- Frank McSherry, Michael Isard, Derek G. Murray, "Scalability! But at what COST?", *HotOS XV*, 2015. <https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry>
- Jordan Tigani, "Big Data is Dead", MotherDuck blog, 2023. <https://motherduck.com/blog/big-data-is-dead/>
- Snowset dataset. <https://github.com/resource-disaggregation/snowset>
- Lexiang Huang et al., "Metastable Failures in the Wild", *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- The Metropolitan Museum of Art, Open Access CSV. <https://github.com/metmuseum/openaccess>
- Art Institute of Chicago, API data dump. <https://github.com/art-institute-of-chicago/api-data>

## Changelog

- **2026-12-26**: `data-models-lab` ADR-002 ([schema evolution](data-models-lab/adr/ADR-002-schema-evolution.md)), from its evolution ledger: Chicago added to every store by seven measured changes.
- **2026-12-25**: `data-models-lab` adopts one naming scheme (ingest / projection / queries by store).
- **2026-12-25**: `data-models-lab` ADR-001 final: Neo4j made conditional.
- **2026-12-25**: `data-models-lab` ADR-001 accepted after the absorption test: Postgres (with a JSONB read model) and Neo4j; MongoDB dropped.
- **2026-12-25**: `data-models-lab` ADR-001 (data model selection).
- **2026-12-25**: `data-models-lab` status: document and graph models built, all three measured under one protocol.
- **2026-12-25**: Added `data-models-lab`.
- **2026-12-20**: Added `metastable-lab`; `snowset-cost` status points to its Session 1 findings; References section.
- **2026-11-21**: Created with `snowset-cost`.
