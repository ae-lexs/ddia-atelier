# DDIA Atelier

Hands-on experiments with ideas from data-intensive systems. Each lab is a self-contained Docker workspace driven by `make`.

## Labs

| Lab | Chapter | Question | Status |
|---|---|---|---|
| [`snowset-lab/`](snowset-lab/) | 1 | Do the COST argument and "Big Data Is Dead" hold on Snowflake's Snowset trace? | Phase 1 (DuckDB): session 1 findings |
| [`metastable-lab/`](metastable-lab/) | 2 | Can a metastable failure be reproduced in a small cached service, measured, and removed one mitigation at a time? | Sessions 1–4 done; ADR-001 accepted |
| [`data-models-lab/`](data-models-lab/) | 3, 5 | What does each data model make easy, painful or impossible for one domain, and what does a schema change cost in each? | Phase 2 done; ADR-001 and ADR-002 accepted |
| [`derivation-lab/`](derivation-lab/) | 4 | Which derived copy of one Postgres table (index, materialized view, columnar copy) earns its place for a read target and a freshness budget, and who pays for it? | Baseline session 1 of 2 and brief 02 measured; ADR-001 proposed |

Each lab's README has the details: its working agreement, baseline, results and how to pick it up again.

## Shared documents

- [`docs/lab-template.md`](docs/lab-template.md): the structure every lab follows, plus the writing standard.
- [`docs/measurement-protocol.md`](docs/measurement-protocol.md): protocol v1, which labs cite instead of restating.
- [`docs/lab-structure-audit.md`](docs/lab-structure-audit.md): the audit the template came from.

## References

- Frank McSherry, Michael Isard, Derek G. Murray, "Scalability! But at what COST?", *HotOS XV*, 2015. <https://www.usenix.org/conference/hotos15/workshop-program/presentation/mcsherry>
- Jordan Tigani, "Big Data is Dead", MotherDuck blog, 2023. <https://motherduck.com/blog/big-data-is-dead/>
- Snowset dataset. <https://github.com/resource-disaggregation/snowset>
- Lexiang Huang et al., "Metastable Failures in the Wild", *OSDI '22*. <https://www.usenix.org/conference/osdi22/presentation/huang-lexiang>
- The Metropolitan Museum of Art, Open Access CSV. <https://github.com/metmuseum/openaccess>
- NYC TLC, trip record data. <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>
- Art Institute of Chicago, API data dump. <https://github.com/art-institute-of-chicago/api-data>

## Changelog

- **2026-12-28**: `derivation-lab` added.
- **2026-12-26**: Lab template and protocol v1 applied to every lab; `snowset-cost` renamed `snowset-lab`.
- **2026-12-26**: Cross-lab structure audit (1c0cf9a).
- **2026-12-26**: `data-models-lab` ADR-002, schema evolution (2d6f379).
- **2026-12-25**: `data-models-lab` added; ADR-001 (a0687a5, final 691fccb).
- **2026-12-20**: `metastable-lab` listed; References section.
- **2026-11-21**: Created with `snowset-cost` (f18902c).
