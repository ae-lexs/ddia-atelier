# Brief 01: DDIA chapter 5 lab, profile and the direct change

## Context

This opens the chapter 5 lab (Encoding and Evolution) in `ae-lexs/ddia-atelier`.

**Question:** when the meaning or shape of a stored record changes while old and new code run side by side, which check catches which kind of break, and who pays for keeping every reader correct?

**The change:** a taxi trip's money goes from decimal dollars (`23.75`) to an integer in the currency's smallest unit plus a currency code (`2375`, `usd`), the way Stripe's API represents money.

This brief covers the first half: what the data holds, and what breaks when the change is made in one jump. Brief 02 makes the same change safely.

Read `docs/lab-template.md` and `docs/measurement-protocol.md` first. This brief states only what they don't.

## Concepts the lab tests

| Concept | From | Where it shows up | Brief |
|---|---|---|---|
| Data that leaves a service carries an identity, a version and a time | Helland | the envelope around each record | 01 |
| Most upgrade failures come from two versions meeting, and a small repeatable test finds them | Zhang et al., SOSP 2021 | the grid of writer and reader versions; golden records | 01 |
| Teach the readers first, switch the writers second | Amazon, rollback safety | the rollout, and a rollback at every step | 02 |
| Middle states keep at most two versions live | Rae et al., F1 | the steps of the change | 02 |
| A chain of small converters, each knowing one change | Stripe, API versioning | reading old records without a migration | 02 |
| Check meaning with rules and with history | Schelter et al., Deequ | checks on the values, month by month | 01 profile, 02 checks |

## Where

- New folder `evolution-lab/`, following the template. Commits prefixed `evolution-lab:`.
- Local commits only until `make check-labs` passes.

## Part A. Profile → `reports/PROFILE.md`

`derivation-lab/reports/PROFILE.md` already covers columns, types, nulls, ranges and duplicates per month. Link to it, and don't measure those again. Add only what this lab needs, from the **raw** files: `derivation-lab/ingest/trips.py` removes the second copies and the negative fares, and this lab needs to see them.

1. **Does the money add up?** Per month: how many rows have `total_amount` equal to the sum of their other money columns, to the cent. For the rest, the size of the difference and which `payment_type` and vendor they come from.
2. **What does an empty value mean?** `congestion_surcharge` and `Airport_fee` are null in 27.67% of rows, always together with `payment_type` 0. Count null and zero separately, per month. If null is read as 0, how many rows then add up, and how many don't?
3. **What would a history check see?** Per month: row count, total fare, null rate per money column, and the number of row pairs with the same vendor, times and zones. The known case is vendor 1 from July on, where those pairs jump. Say which of these numbers moves and which doesn't.
4. **How big is the job?** Rows and bytes for the proposed months, and the time to read them on this machine.

Numbers and samples only, no recommendations in the report.

**Stop here.** Show me:

- the four results;
- the proposed version 1 record: its fields, and which of the 10 money columns it keeps;
- the months and number of rows to use;
- anything that contradicts the candidate decisions below.

Wait for my decisions before part B.

## Part B. Version 1, then the direct change

### 1. Version 1

- One writer service, one reader and one place where records are stored.
- The reader is a finance report: trips and total money per day.
- Each stored record has an envelope: a record id, the schema version, the time the fact was true, and the encoded bytes.
- Check it: the report matches the source on row count and on total money, to the cent.
- Save a small set of version 1 records as **golden records**, committed, with the values a correct reader must return. Include a null, a zero, a negative fare and a large fare.

### 2. The direct change, three ways

Each is one jump from version 1 to version 2, with no middle state:

| Variant | What changes |
|---|---|
| A. New type, same field | The field keeps its identity in the schema and becomes an integer |
| B. New unit, same type | Name and type stay. The value is now in the smallest unit |
| C. New field | A new field and a currency are added, and the old field is no longer written |

**Stop before running them.** Show me the grid below, empty, and ask for my predictions. Record them in `docs/predictions.md`.

### 3. Run the grid

For version 1 and for each variant, run every pairing: old and new writer with old and new reader, over the same records. For each pairing report:

- records read correctly;
- records that fail to parse, so somebody notices;
- records that parse and give a **wrong value**, so nobody does;
- the error in the report's total, in dollars.

Then report which of these caught it: the schema compatibility check, the golden records, the reader's own errors, or nothing.

Results go to `reports/DIRECT-CHANGE.md`, with raw output in `runs/<run-id>/`. These are counts, not timings, so one run is enough if a second gives identical counts. Say that it did.

**Stop.** Show me the grid next to my predictions. I choose what brief 02 builds.

## Decided

- **Protocol Buffers** for the encoding (Alexis, 2026-12-29), with `buf breaking` as the schema check. State which `buf` rule category is used, because it decides what gets flagged. The alternative was Avro, which needs the writer's schema to read anything and so moves work to a registry.

## Candidate decisions

Starting points, not conclusions.

- **Postgres** as the store: one table of envelopes, with the same version and limits as `derivation-lab`. No Kafka: a broker would add delivery problems this lab doesn't ask about.
- **May, June and July 2026.** May has no `request_source`, and July is when the second copies start. Use the checksums pinned in `derivation-lab/ingest/sources.json`.
- **The two writers and two readers** are the same tools image started with a version setting, not separate codebases.
- **Yen:** the taxi data has only dollars. Yen has no smaller unit, so 2000 means 2,000 yen and not 20. If we test it, the records are synthetic, labeled as such, and never mixed into the taxi totals.

## Working agreement so far

| Artifact | Written by |
|---|---|
| The question "what protects the meaning?", and the choice to test all six concepts in one lab | Alexis |
| Stripe's format for the money | proposed by Alexis |
| The six concepts, the dataset and the money change | proposed by Claude, accepted by Alexis |
| Protocol Buffers for the encoding | proposed by Claude, chosen by Alexis over Avro |
| The three variants and the candidate decisions | proposed by Claude, not yet accepted |
| This brief | Claude |

## README and root index

Fill the template's required sections as their content exists. Add the lab to the root README's table, and chapter 5 to "Readings by chapter":

- Pat Helland, "Data on the Outside versus Data on the Inside". <https://cacm.acm.org/?p=114230>
- Amazon Builders' Library, "Ensuring rollback safety during deployments". <https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments>
- Yongle Zhang et al., "Understanding and Detecting Software Upgrade Failures in Distributed Systems", SOSP 2021. <https://doi.org/10.1145/3477132.3483577>
- Brandur Leach, "APIs as infrastructure: future-proofing Stripe with versioning". <https://stripe.com/blog/api-versioning>
- Sebastian Schelter et al., "Automating Large-Scale Data Quality Verification", PVLDB 2018. <https://doi.org/10.14778/3229863.3229867>
- Ian Rae et al., "Online, Asynchronous Schema Change in F1", PVLDB 2013. <https://doi.org/10.14778/2536222.2536230>

## Done when

- From a clean clone, `make up`, `make fetch-data` and `make profile` reproduce `PROFILE.md`; after my decisions, one more target reproduces `DIRECT-CHANGE.md`.
- The version 1 report matches the source on row count and total money.
- Every cell of the grid has a number, and my predictions were recorded before the run.

## Out of scope

- Middle states, dual writes, converters, backfill, rollback and the checks on meaning. Those are brief 02.
- Kafka, a schema registry service, Spark, Deequ itself, and any machine learning.
- The chapter 3 parser contract. It comes after this lab.
- The realtime messaging platform.
