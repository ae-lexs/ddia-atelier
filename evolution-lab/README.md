# evolution-lab

**Question:** when the meaning or shape of a stored record changes while old and new code run side by side, which check catches which kind of break, and who pays for keeping every reader correct? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 5 (Encoding and Evolution).

**Primary source:** Yongle Zhang et al., "Understanding and Detecting Software Upgrade Failures in Distributed Systems", *SOSP 2021*.

## Start here

**In short:** a taxi trip's money is stored as dollars (`23.75`) and has to become a whole number of cents plus a currency (`2375`, `usd`). You'll see what the real data holds, what breaks when old and new programs meet after one jump, and what the same change costs when it's made in steps.

| I want to… | Go to | Needs |
|---|---|---|
| Understand it by doing | **[Walkthrough](docs/WALKTHROUGH.md)** | about 20 minutes, no download |
| See the idea in pictures | [Chapter 5 lecture](docs/pdf/ch5-changing-data-safely.pdf), a PDF snapshot | nothing |
| Know what was decided, and why | [ADR-001](adr/ADR-001-new-field-in-three-steps.md) | nothing |
| Check the numbers | [`PROFILE.md`](reports/PROFILE.md), [`VERSION-1.md`](reports/VERSION-1.md), [`DIRECT-CHANGE.md`](reports/DIRECT-CHANGE.md), [`STEPS.md`](reports/STEPS.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker; a 200 MB download and about 5 GB of disk; the grid takes about 20 minutes |

## Status

Closed. [ADR-001](adr/ADR-001-new-field-in-three-steps.md) is accepted: add a new field in three steps, and never reuse the old one. The lab's reader doesn't follow its truth rule yet (section 8, risk 1).

## Concepts and readings

- The [chapter 5 lecture](docs/pdf/ch5-changing-data-safely.pdf): six ideas on how a change to stored data goes wrong and how to make it safely, each with its walkthrough step.
- [`docs/sources.md`](docs/sources.md): what was read, what each source says, and where it shows in this lab.
- **Two directions:** new code reads old data, and old code reads new data. Side by side, both must work.
- **A field's meaning isn't in the bytes.** They hold a number and a wire type. The name and the unit are only in the schema.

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
| `make check-schema` | Check a schema change before it ships: `buf breaking`, golden records both ways, and both forms agree. Needs no database and no download. `CANDIDATE=a`, `b`, `c`, `wrong-unit-new`, `wrong-unit-old`, `wrong-unit-after` or `reserve-old` checks a change that must fail |
| `make check-schema-proof` | Every candidate at once: the steps must pass and the rest must fail |
| `make steps` | The change in steps, twice, over every record: 27 to 40 min on this machine |
| `make costs` | Time and disk for each form, one month, two sessions: about 20 min. Run it alone, after `make up` and `make fetch-data` |
| `make steps-report` | Write `reports/STEPS.md` from the committed runs |
| `make check-readers` | Before the old field stops being written: did every reader in [`service/readers.json`](service/readers.json) report recently, and does it read the new field? |
| `make versions` | Who runs which version now |
| `make check-readers-proof` | The four cases of `check-readers`, with real readers running (under a minute) |
| `make start-reader NAME=… SCHEMA=…`, `make stop-reader NAME=…` | A reader that keeps running and reports its version; `REPORT=off` keeps it silent |
| `make try-bytes`, `make try-write`, `make try-read`, `make try-reset` | Nine trips in a table of their own, for the [walkthrough](docs/WALKTHROUGH.md) |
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
| Asking which readers are still on version 1 (`make check-readers`) | Alexis |
| ADR-001's rules: always write both fields, the old one is the truth until the check agrees, a disagreement is a bug | Alexis |
| ADR-001, the text | drafted by Claude from Alexis's outline; accepted by Alexis on 2026-12-31, with two edits |
| Walkthrough, sources table | Claude, to Alexis's outline |
| The chapter 5 lecture | Claude, in the chat |
| The practice card | the question, and what comes first in the check: Alexis. The rest: drafted by Claude from Alexis's candidates |
| Briefs 01, 02 and 03 | Claude |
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
├── service/        # writer.py, reader.py, what each version knows (versions.py), what they report (reports.py), and the checks
├── golden/         # the golden records
├── measure/        # estimate.py (time and disk before loading), grid.py, steps.py, costs.py, and their reports
├── reports/        # PROFILE.md, VERSION-1.md, DIRECT-CHANGE.md, STEPS.md
├── runs/           # raw output of the estimate, the grid, the steps and the costs
├── adr/            # ADR-001
├── docs/           # WALKTHROUGH.md, sources.md, predictions.md, briefs/, findings/, pdf/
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
- **`make check-readers` names a reader that is behind or silent,** and misses one that isn't on its list ([`STEPS.md`](reports/STEPS.md), section 6).

## Decisions

- [ADR-001](adr/ADR-001-new-field-in-three-steps.md) (accepted): when a value's meaning or type changes, add a new field, in three steps. Both fields are always written, and when the third step is safe.

## Findings

[`docs/findings/README.md`](docs/findings/README.md): `extra` has two meanings, and null is not zero.

## What transfers

**The portable tool: a practice card** for a change to stored data that old and new programs share:

| Slot | What to use | Here |
|---|---|---|
| **Question** | Am I changing what this data means, and not only its shape? If so, who still uses the old meaning, and how would I know? | proposed |
| **Measurement** | Every service reports which schema version it reads and which it writes | built in this lab: `make versions` |
| **Check** | 1. **Compare old and new on every record.** It is what works both here and in the credit-line parser below.<br/>2. Golden records, in both directions. They only catch what they contain.<br/>3. A schema comparison.<br/>4. Every known reader up to date before the old field goes, and the owner accepts that the old version can't come back | built in this lab: [`make steps`](reports/STEPS.md) compares every record; `make check-schema` compares the golden ones; `make check-readers` |
| **Way back** | Can I go back, until when, and what does it cost?<br/>**The code:** each release rolls back alone, for as long as the older code can read everything stored.<br/>**The stored data:** rolling back the code doesn't roll back the records. The way back closes at the first record the older readers can't read, so know which step writes it.<br/>**The copies:** each one goes back only when it's rebuilt or written again. If a copy is yours, count the rebuild; if it's somebody else's, you can't take it back | measured in this lab for the code and the stored records ([`STEPS.md`](reports/STEPS.md), section 3): version 1 readers can return until the end of step 2, and not after the first record with only the new field. Rolling back step 3 leaves the 11,458,193 already stored. Copies: the lab has none |
| **Game day** | In a test environment first: move half the writers, read the report, roll back, read it again. **Pass:** the report equals a known-correct one every time, record by record and not only in total. **Stop:** at the first difference, or as soon as a known reader goes silent | proposed. The lab did this with stored records ([`STEPS.md`](reports/STEPS.md), section 2), not with a live deployment |

**Where it applies:** records that outlive the program that wrote them, or cross between services released at different times. You also need a list of the readers.

**Where it breaks down:**

- **Readers you can't list,** such as customers or another company. The check can't speak for them, so the old field may have to stay.
- **A meaning that changes at the source.** Nobody on your side makes a change, so the question is never asked. It has happened in this lab's data ([finding](docs/findings/source-extra-has-two-meanings.md)).
- **Readers that interpret text.** With no field for the meaning, there is nothing for a schema comparison to compare. See below.

**Tried on:** the credit-line parser of [`data-models-lab`](../data-models-lab/). On paper, on 2026-12-31, from its [ADR-002](../data-models-lab/adr/ADR-002-schema-evolution.md) and [`REPARSE-credit.md`](../data-models-lab/reports/REPARSE-credit.md). Version 1 of the parser changed how a museum's credit line is split into donors, and 12 of the Met's artworks were recorded as broken by it.

**The real result,** the same day, once the comparison was built and run on every record of both museums ([`check-credit`](../data-models-lab/ingest/check_credit.py), in that lab): version 1 lost a donor in **8 artworks, 3 in the Met and 5 in Chicago**, which had never been checked. Version 2 fixes 4 of them. The other 4 are known, and listed by name ([`REPARSE-credit-v2.md`](../data-models-lab/reports/REPARSE-credit-v2.md)).

| Slot | Would it have caught them? |
|---|---|
| Question | **No,** but it points at another loss. The donors' names changed, and a second program looked them up by the old name: 134 matches were lost ([ledger](../data-models-lab/reports/EVOLUTION-LEDGER.md), change 6) |
| Measurement | **No.** Every row already carried its parser's version. That says who wrote a row, not whether it's right |
| Check: schema comparison | **No.** The credit line is text before and after |
| Check: golden records | **Only by luck.** One of them would have to be an affected line, out of about half a million |
| Check: old and new side by side, on every record | **Yes.** It's how they were found, all 8. But a parser is meant to change some answers, so "both are equal" flags all 731 changed artworks, and somebody has to sort them |
| Way back | **It wouldn't have caught them,** but it's what makes them repairable. The credit line is kept, so any version can be run again over it. The cost is a reparse and a rebuild of the copies, rehearsed in that lab ([ADR-003](../data-models-lab/adr/ADR-003-one-meaning-for-external-data.md), decision 5) |
| Game day | **Not from the totals.** The number of Met lines with a donor is the same before and after, because two lines lost their only donor and two gained their first. |

**What it showed:**

- **For a reader's logic, only the comparison on every record works.** The card needs a second rule there: which differences are expected. `check-credit` has one: a changed name is fine, a lost one isn't, unless it's on a list of accepted losses with their causes.
- **An unchanged total can hide a loss.** That is why the game day compares record by record.
- **The 12 weren't all losses, because the rule wasn't written down.** `check-credit` writes it: a donor is lost if the old name isn't part of any new name, and no new name is part of it. By that rule the Met has 3 losses: objects 11969, 482551 and 489009. The other 9 are repairs: `Inc. Purchase Fund` became `Warner Communications, Inc. Purchase Fund`.
- **A check covers only the sources it's run on.** The first report listed the Met's changes only, and Chicago had more losses than the Met.

## Lectures

- [Chapter 5: changing data safely](docs/pdf/ch5-changing-data-safely.pdf). The PDF is a snapshot of an interactive page.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- The database volume is local; `make up && make write` rebuilds version 1's records.
- `make start-reader` leaves a container running; `make stop-reader NAME=…` stops it.

## References

### Readings

- Pat Helland. "Data on the Outside versus Data on the Inside." <https://cacm.acm.org/?p=114230>
- Amazon Builders' Library. "Ensuring rollback safety during deployments." <https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments>
- Yongle Zhang et al. "Understanding and Detecting Software Upgrade Failures in Distributed Systems." *SOSP 2021*. <https://doi.org/10.1145/3477132.3483577>
- Brandur Leach. "APIs as infrastructure: future-proofing Stripe with versioning." <https://stripe.com/blog/api-versioning>
- Sebastian Schelter et al. "Automating Large-Scale Data Quality Verification." *PVLDB 2018*. <https://doi.org/10.14778/3229863.3229867>
- Ian Rae et al. "Online, Asynchronous Schema Change in F1." *PVLDB 2013*. <https://doi.org/10.14778/2536222.2536230>

### Other sources

What each source says, and where it shows: [`docs/sources.md`](docs/sources.md).

- Martin Kleppmann, Chris Riccomini. *Designing Data-Intensive Applications*, 2nd ed. O'Reilly. Ch. 5.
- Protocol Buffers, field presence. <https://protobuf.dev/programming-guides/field_presence/>
- Protocol Buffers, encoding and updating a message type. <https://protobuf.dev/programming-guides/encoding/>, <https://protobuf.dev/programming-guides/proto3/#updating>
- NYC TLC, yellow trips data dictionary, 2026-11-05. <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>
- Stripe, supported currencies. <https://docs.stripe.com/currencies>
- Danilo Sato, "Parallel Change", 2014. <https://martinfowler.com/bliki/ParallelChange.html>
- Buf, breaking change detection. <https://buf.build/docs/breaking/>
- NYC TLC, trip record data. <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>

## Changelog

- **2026-12-31**: Chapter 5 lecture updated: “Way back” on the practice card.
- **2026-12-31**: The practice card has the new slot, “Way back”, from `STEPS.md`, section 3.
- **2026-12-31**: “Tried on” has the real result, 8 artworks in two museums, and the rule that counts them; the parser fix is done.
- **2026-12-31**: Chapter 5 lecture, a PDF snapshot; the practice card labeled as the portable tool.
- **2026-12-31**: ADR-001 accepted; the practice card's question and check order are Alexis's.
- **2026-12-31**: `make check-readers`; ADR-001 proposed; walkthrough, sources table and practice card.
- **2026-12-30**: The change in steps: `make check-schema`, every step and rollback, costs, `STEPS.md`.
- **2026-12-29**: The direct change, three ways: predictions, grid, `DIRECT-CHANGE.md`.
- **2026-12-29**: Version 1: schema, envelopes, writer, reader, golden records, `VERSION-1.md`; two findings.
- **2026-12-29**: Created: tools image, three pinned months of trips, `PROFILE.md`.
