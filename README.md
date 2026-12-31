# DDIA Atelier

Hands-on experiments with ideas from data-intensive systems. Each lab is a self-contained Docker workspace driven by `make`.

## Labs

| Lab | Start with | Chapter | Question | Status |
|---|---|---|---|---|
| [`snowset-lab/`](snowset-lab/) | **[Walkthrough](snowset-lab/docs/WALKTHROUGH.md)** | 1 | Do the COST argument and "Big Data Is Dead" hold on Snowflake's Snowset trace? | Session 1 done (DuckDB); Spark not started |
| [`metastable-lab/`](metastable-lab/) | **[Walkthrough](metastable-lab/docs/WALKTHROUGH.md)** | 2 | Can a metastable failure be reproduced in a small cached service, measured, and removed one mitigation at a time? | Sessions 1–4 done; ADR-001 accepted |
| [`data-models-lab/`](data-models-lab/) | **[Walkthrough](data-models-lab/docs/WALKTHROUGH.md)** | 3, 5 | What does each data model make easy, painful or impossible for one domain, and what does a schema change cost in each? | Phase 2 done; ADR-001, ADR-002 and ADR-003 accepted |
| [`derivation-lab/`](derivation-lab/) | **[Walkthrough](derivation-lab/docs/WALKTHROUGH.md)** | 4 | Which derived copy of one Postgres table (index, materialized view, columnar copy) earns its place for a read target and a freshness budget, and who pays for it? | ADR-001 accepted; repeat run pending |
| [`evolution-lab/`](evolution-lab/) | **[Walkthrough](evolution-lab/docs/WALKTHROUGH.md)** | 5 | When a stored record's meaning or shape changes while old and new code run side by side, which check catches which break, and who pays for keeping every reader correct? | Closed; ADR-001 accepted |

New here? Pick a lab and open its walkthrough: it rebuilds the main idea step by step, from a clean clone, with Docker and `make`. Each lab's README opens with "Start here", which says what the lab is about and where everything is.

## Shared documents

- [`docs/lab-template.md`](docs/lab-template.md): the structure every lab follows, plus the writing standard. `make check-labs` checks every lab against it, and GitHub Actions runs it on every push.
- [`docs/measurement-protocol.md`](docs/measurement-protocol.md): protocol v1, which labs cite instead of restating.
- [`docs/lab-structure-audit.md`](docs/lab-structure-audit.md): the audit the template came from.

## Readings by chapter

What Alexis read for each chapter. Full citations are in each lab's README.

- **1. Trade-Offs in Data Systems Architecture** ([`snowset-lab/`](snowset-lab/)): [Building An Elastic Query Engine on Disaggregated Storage](https://www.usenix.org/conference/nsdi20/presentation/vuppalapati); [Scalability! But at what COST?](https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry); [Big Data Is Dead](https://motherduck.com/blog/big-data-is-dead/); [Dapper, a Large-Scale Distributed Systems Tracing Infrastructure](https://research.google/pubs/dapper-a-large-scale-distributed-systems-tracing-infrastructure/); [Amazon Aurora: Design Considerations for High Throughput Cloud-Native Relational Databases](https://doi.org/10.1145/3035918.3056101); [Datensparsamkeit](https://martinfowler.com/bliki/Datensparsamkeit.html).
- **2. Defining Nonfunctional Requirements** ([`metastable-lab/`](metastable-lab/)): [The Tail at Scale](https://www.barroso.org/publications/TheTailAtScale.pdf); [Monitoring Distributed Systems (*Site Reliability Engineering*, ch. 6)](https://sre.google/sre-book/monitoring-distributed-systems/); [Addressing Cascading Failures (*Site Reliability Engineering*, ch. 22)](https://sre.google/sre-book/addressing-cascading-failures/); [Metastable Failures in the Wild](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang); [How Complex Systems Fail](https://how.complexsystems.fail/); [When Imperfect Systems are Good, Actually: Bluesky's Lossy Timelines](https://jazco.dev/2025/02/19/imperfection/).
- **3. Data Models and Query Languages** ([`data-models-lab/`](data-models-lab/)): [A Relational Model of Data for Large Shared Data Banks](https://doi.org/10.1145/362384.362685); [Schemaless Data Structures](https://martinfowler.com/articles/schemaless/); [What Goes Around Comes Around... And Around...](https://db.cs.cmu.edu/papers/2024/whatgoesaround-sigmodrec2024.pdf); [TAO: Facebook's Distributed Data Store for the Social Graph](https://www.usenix.org/conference/atc13/technical-sessions/presentation/bronson); [gh-ost: GitHub's online schema migration tool for MySQL](https://github.blog/news-insights/company-news/gh-ost-github-s-online-migration-tool-for-mysql/).
- **4. Storage and Retrieval** ([`derivation-lab/`](derivation-lab/)): [Designing Access Methods: The RUM Conjecture](https://doi.org/10.5441/002/edbt.2016.42); [The Internals of PostgreSQL](https://www.interdb.jp/pg/); [Evolution of Development Priorities in Key-value Stores Serving Large-scale Applications: The RocksDB Experience](https://www.usenix.org/conference/fast21/presentation/dong); [Column-Stores vs. Row-Stores: How Different Are They Really?](https://doi.org/10.1145/1376616.1376712); [OLTP Through the Looking Glass, and What We Found There](https://doi.org/10.1145/1376616.1376713).
- **5. Encoding and Evolution** ([`evolution-lab/`](evolution-lab/)): [Data on the Outside versus Data on the Inside](https://cacm.acm.org/?p=114230); [Ensuring rollback safety during deployments](https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments); [Understanding and Detecting Software Upgrade Failures in Distributed Systems](https://doi.org/10.1145/3477132.3483577); [APIs as infrastructure: future-proofing Stripe with versioning](https://stripe.com/blog/api-versioning); [Automating Large-Scale Data Quality Verification](https://doi.org/10.14778/3229863.3229867); [Online, Asynchronous Schema Change in F1](https://doi.org/10.14778/2536222.2536230).

## References

- Snowset dataset. <https://github.com/resource-disaggregation/snowset>
- The Metropolitan Museum of Art, Open Access CSV. <https://github.com/metmuseum/openaccess>
- NYC TLC, trip record data. <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>
- Art Institute of Chicago, API data dump. <https://github.com/art-institute-of-chicago/api-data>

## Changelog

- **2026-12-31**: `data-models-lab` ADR-003 accepted; second chapter 3 lecture.
- **2026-12-31**: `data-models-lab` ADR-003 proposed.
- **2026-12-31**: Chapter 5 lecture; the lab template requires a sources table and a practice card from `evolution-lab` on.
- **2026-12-31**: `evolution-lab` ADR-001 accepted; walkthrough.
- **2026-12-30**: `evolution-lab`, the change in steps.
- **2026-12-29**: `evolution-lab` added; chapter 5 readings.
- **2026-12-29**: Documentation is Markdown and PDF only; the seven HTML lecture pages are removed, and their PDF snapshots stay.
- **2026-12-29**: `make check-labs` also checks a new lab's setup, folders, ADRs and reports; labs no longer generate PDFs.
- **2026-12-29**: "Start here" in every lab; `make check-labs`, also in GitHub Actions.
- **2026-12-29**: A walkthrough for every lab, required by the lab template.
- **2026-12-29**: `derivation-lab` ADR-001 accepted; chapter 4 lecture.
- **2026-12-29**: "Readings by chapter" added.
- **2026-12-28**: `derivation-lab` added.
- **2026-12-26**: Lab template and protocol v1 applied to every lab; `snowset-cost` renamed `snowset-lab`.
- **2026-12-26**: Cross-lab structure audit (1c0cf9a).
- **2026-12-26**: `data-models-lab` ADR-002, schema evolution (2d6f379).
- **2026-12-25**: `data-models-lab` added; ADR-001 (a0687a5, final 691fccb).
- **2026-12-20**: `metastable-lab` listed; References section.
- **2026-11-21**: Created with `snowset-cost` (f18902c).
