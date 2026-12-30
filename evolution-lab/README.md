# evolution-lab

**Question:** when the meaning or shape of a stored record changes while old and new code run side by side, which check catches which kind of break, and who pays for keeping every reader correct? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 5 (Encoding and Evolution).

**Primary source:** Yongle Zhang et al., "Understanding and Detecting Software Upgrade Failures in Distributed Systems", *SOSP 2021*.

## Start here

**In short:** a taxi trip's money is stored as dollars (`23.75`) and has to become a whole number of cents plus a currency (`2375`, `usd`). You'll see what the real data holds, what breaks when old and new programs meet after one jump, and what the same change costs when it's made in steps.

| I want to… | Go to | Needs |
|---|---|---|
| Check the numbers | [`PROFILE.md`](reports/PROFILE.md), [`VERSION-1.md`](reports/VERSION-1.md), [`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), [`STEPS.md`](reports/STEPS.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker; a 200 MB download and about 5 GB of disk; the grid takes about 20 minutes |

## Status

Briefs 01 and 02 are done: the direct change breaks readers silently ([`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md)), and the same change in steps keeps every reader correct ([`STEPS.md`](reports/STEPS.md)). Next: the ADR, the walkthrough, the sources table and the practice card.

## Method

Most results are counts, which don't vary between runs. The timings, in `PROFILE.md` and in section 4 of `STEPS.md`, follow [protocol v1](../docs/measurement-protocol.md) §2, with a new container in place of a restarted engine.

**Version 1**, as decided on 2026-12-29:

- **Record:** [`schema/v1/trip.proto`](schema/v1/trip.proto). Total, fare and congestion surcharge as `optional double` dollars; vendor, payment type, pickup and drop-off.
- **Envelope:** [`postgres/schema.sql`](postgres/schema.sql). The record id is a row in a pinned file, not a trip. The time is the drop-off, New York local time without a zone.
- **Reader:** trips, total money and congestion surcharge per day, with “surcharge not recorded” counted apart from zero. A null that is read as 0 is a wrong value.
- **Version 2,** three variants in [`schema/a`](schema/a/trip.proto), [`b`](schema/b/trip.proto) and [`c`](schema/c/trip.proto). Their rules are in [`docs/predictions.md`](docs/predictions.md).
- **The change in steps:** [`schema/steps`](schema/steps/trip.proto) holds both forms of the money. The reader takes the new field if it's there, and converts the old one if not.
- **Golden records:** [`golden/v1.json`](golden/v1.json), nine stored records with the values a correct reader must return, taken from the source.

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info` |
| VM memory | 8,321,712,128 bytes (≈7.75 GiB) | `docker info` |
| Container limits | Postgres 3 GiB memory, no CPU limit; tools: none | `compose.yaml` |
| Engine memory | `shared_buffers` 1 GB; the rest are defaults | `compose.yaml` |
| Measured | 2026-12-29 | |

| Piece | Version |
|---|---|
| Postgres | 19.0 |
| Tools image | Python 3.15.3, uv 0.14.0, `buf` 1.76.0; `polars` 2.2.0, `protobuf` 7.37.1, `psycopg` 3.3.11, locked in `tools/uv.lock` |

**Host dependencies:** none beyond Docker and `make`. No port is published.

## Run it

From an empty checkout, run the first four commands in order; `make profile` needs only the first two. `make help` lists every target.

| Command | What it does |
|---|---|
| `make up` | Start Postgres, wait until healthy, build the tools image |
| `make fetch-data` | Download May, June and July 2026 into `data/raw/` (about 200 MB), checked against pinned checksums |
| `make write SCHEMA=v1` | Run the writer over every row: 11,458,193 records, 2.3 GB (under a minute) |
| `make check-v1` | Compare version 1's report with the source, per day and to the cent, and write `reports/VERSION-1.md` |
| `make direct-change` | The grid: every writer against every reader over every record, twice, into `runs/`, then `reports/DIRECT-CHANGE.md` (about 20 min) |
| `make direct-change-report` | Only the report, from the committed run |
| `make check-schema` | Check a schema change before it ships: `buf breaking`, golden records both ways, and both forms agree. Needs no database and no download. `CANDIDATE=a`, `b`, `c`, `wrong-unit-new` or `wrong-unit-old` checks a change that must fail |
| `make check-schema-proof` | Every candidate at once: the steps must pass and the rest must fail |
| `make steps` | The change in steps, twice, over every record: 27 to 40 min on this machine |
| `make costs` | Time and disk for each form, one month, two sessions: about 20 min. Run it alone, after `make up` and `make fetch-data` |
| `make steps-report` | Write `reports/STEPS.md` from the committed runs |
| `make read SCHEMA=v1 STORED=1` | The reader's report as CSV, in `results/` |
| `make check-golden SCHEMA=v1`, `make golden` | Read the golden records and compare; pick them again from the source |
| `make estimate` | Time and disk for version 1 and three variants, from a 600,000-row sample |
| `make profile` | Profile the raw files into `reports/PROFILE.md` (under a minute) |
| `make down` / `make reset` | Stop, keeping the volume / stop and delete it |
| `make ps`, `make logs` | Containers and their logs |
| `make lock` | Re-resolve `tools/uv.lock` |

## Working agreement

| Artifact | Written by |
|---|---|
| The question "what protects the meaning?", and the choice to test all six concepts in one lab | Alexis |
| Stripe's format for the money | proposed by Alexis |
| The six concepts, the dataset and the money change | proposed by Claude, accepted by Alexis |
| Protocol Buffers for the encoding | proposed by Claude, chosen by Alexis over Avro |
| Version 1's fields and types, record id, time, months, store | proposed by Claude, accepted by Alexis with four conditions |
| Null must reach the reader and be reported apart from zero; the time and the record id say what they are | Alexis |
| The three variants and the grid's rules | proposed by Claude, accepted by Alexis |
| [Predictions](docs/predictions.md) | Alexis; the outcomes, Claude |
| One hypothesis per brief, agreed before the run, from brief 02 on | Alexis |
| Change C for brief 02 | Alexis |
| Brief 02's hypothesis | agreed with Alexis before the run |
| Briefs 01 and 02 | Claude |
| Schema, writer, reader, checks, the steps, the cost runs, golden records, profile, findings, this README | Claude |

## Data

| Dataset | Source | Terms | Status |
|---|---|---|---|
| Yellow taxi trip records, 2026-05 to 2026-07, monthly Parquet, 197 MB | [NYC TLC trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | [derivation-lab's Data section](../derivation-lab/README.md#data) | profiled |

[`ingest/sources.json`](ingest/sources.json) holds the same URLs and checksums as derivation-lab. `make fetch-data` fails if a published file no longer matches. The files are downloaded, never committed. Unlike derivation-lab, this lab removes no rows.

## Layout

```
.
├── compose.yaml, Makefile, .env.example   # Postgres and a tools container
├── tools/          # the tools image: Dockerfile, pyproject.toml, uv.lock
├── ingest/         # fetch.py, its pinned sources.json, profile.py
├── schema/         # one folder per schema version, and steps/ with both forms: trip.proto
├── postgres/       # schema.sql, the table of envelopes
├── service/        # writer.py, reader.py, what each version knows (versions.py), and the checks
├── golden/         # the golden records
├── measure/        # estimate.py (time and disk before loading), grid.py, steps.py, costs.py, and their reports
├── reports/        # PROFILE.md, VERSION-1.md, DIRECT-CHANGE.md, STEPS.md
├── runs/           # raw output of the estimate, the grid, the steps and the costs
├── docs/           # predictions.md, briefs/, findings/
└── data/, logs/, results/    # downloads and scratch output (git-ignored)
```

## Results

- **Whether a trip's money adds up depends on the vendor.** Vendor 1's surcharges are already inside `extra`; vendor 2's rows with every column present almost always add up ([`PROFILE.md`](reports/PROFILE.md), section 1).
- **Empty is not zero:** read as 0, most rows with empty columns come up short, usually by exactly $2.50 ([`PROFILE.md`](reports/PROFILE.md), section 2).
- **The second copies of July show in the pair count,** and not in the row count, the totals or the null rates ([`PROFILE.md`](reports/PROFILE.md), section 3).

- **Version 1's report matches the source** on every day, on records, money and nulls ([`VERSION-1.md`](reports/VERSION-1.md)).
- **No reader raised an error in any pairing.** When old and new meet in one jump, every break is silent ([`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), section 1).
- **A new unit in the same field passes every schema check,** as predicted, and puts the report off by a factor of 100. The golden records catch the new reader on old records; nothing in brief 01's setup caught the old reader on new ones ([`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), sections 1 and 3).
- **A new type in the same field is read as empty,** in both directions, as predicted ([`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), section 2).
- **Whether `buf` flags the new field depends on the rule category:** `FILE` and `PACKAGE` do, `WIRE_JSON` and `WIRE` don't ([`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), section 3).
- **In steps, no live reader is wrong,** in any step, half-moved state or rollback ([`STEPS.md`](reports/STEPS.md), section 2).
- **Version 1 readers can't return after the first record that holds only the new field,** and rolling the writers back doesn't reopen that ([`STEPS.md`](reports/STEPS.md), section 3).
- **The steps cost more than storage and releases:** the reader pays for as long as old records are kept. The writer's time didn't differ beyond the noise ([`STEPS.md`](reports/STEPS.md), section 4).
- **Cents written into the old field get past `buf` and the golden records.** Only comparing both fields catches them ([`STEPS.md`](reports/STEPS.md), section 5).

## Findings

[`docs/findings/README.md`](docs/findings/README.md): `extra` has two meanings, and null is not zero.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- The database volume is local; `make up && make write` rebuilds version 1's records.
- Next: the ADR, the walkthrough, the sources table and the practice card.
- The repo's template check fails for this lab until it has a walkthrough, so its commits stay local.

## References

### Readings

- Pat Helland. "Data on the Outside versus Data on the Inside." <https://cacm.acm.org/?p=114230>
- Amazon Builders' Library. "Ensuring rollback safety during deployments." <https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments>
- Yongle Zhang et al. "Understanding and Detecting Software Upgrade Failures in Distributed Systems." *SOSP 2021*. <https://doi.org/10.1145/3477132.3483577>
- Brandur Leach. "APIs as infrastructure: future-proofing Stripe with versioning." <https://stripe.com/blog/api-versioning>
- Sebastian Schelter et al. "Automating Large-Scale Data Quality Verification." *PVLDB 2018*. <https://doi.org/10.14778/3229863.3229867>
- Ian Rae et al. "Online, Asynchronous Schema Change in F1." *PVLDB 2013*. <https://doi.org/10.14778/2536222.2536230>

### Other sources

- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly. Ch. 5.
- Protocol Buffers, field presence. <https://protobuf.dev/programming-guides/field_presence/>
- Buf, breaking change detection. <https://buf.build/docs/breaking/>
- NYC TLC, trip record data. <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>

## Changelog

- **2026-12-30**: The change in steps: `make check-schema`, every step and rollback, costs, `STEPS.md`.
- **2026-12-29**: The direct change, three ways: predictions, grid, `DIRECT-CHANGE.md`.
- **2026-12-29**: Version 1: schema, envelopes, writer, reader, golden records, `VERSION-1.md`; two findings.
- **2026-12-29**: Created: tools image, three pinned months of trips, `PROFILE.md`.
