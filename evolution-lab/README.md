# evolution-lab

**Question:** when the meaning or shape of a stored record changes while old and new code run side by side, which check catches which kind of break, and who pays for keeping every reader correct? Companion to *Designing Data-Intensive Applications* (2nd ed.), chapter 5 (Encoding and Evolution).

**Primary source:** Yongle Zhang et al., "Understanding and Detecting Software Upgrade Failures in Distributed Systems", *SOSP 2021*.

## Start here

**In short:** a taxi trip's money is stored as dollars (`23.75`) and has to become a whole number of cents plus a currency (`2375`, `usd`). You'll see what the real data holds, and then what breaks when old and new programs meet.

| I want to… | Go to | Needs |
|---|---|---|
| Check the numbers | [`PROFILE.md`](reports/PROFILE.md) | nothing |
| Run the experiments | [Run it](#run-it) | Docker; a 200 MB download |

## Status

The raw data is profiled ([`reports/PROFILE.md`](reports/PROFILE.md)). Version 1 and the direct change ([brief 01](docs/briefs/BRIEF-01-profile-and-direct-change.md), part B) wait for Alexis's decisions. The walkthrough doesn't exist yet.

## Method

The report's results are counts, which don't vary between runs. The one timing, reading the files, follows [protocol v1](../docs/measurement-protocol.md) §2, with a new container in place of a restarted engine.

## Environment and baseline

| Resource | Value | How measured |
|---|---|---|
| CPUs | 10 | `docker info` |
| VM memory | 8,321,712,128 bytes (≈7.75 GiB) | `docker info` |
| Container limits | tools: none | `compose.yaml` |
| Engine memory | no engine yet | |
| Measured | 2026-12-29 | |

| Piece | Version |
|---|---|
| Tools image | Python 3.15.3, uv 0.14.0; `polars` 2.2.0, locked in `tools/uv.lock` |

**Host dependencies:** none beyond Docker and `make`. No port is published.

## Run it

From an empty checkout, run the first three commands in order. `make help` lists every target.

| Command | What it does |
|---|---|
| `make up` | Build the tools image; there is no service to start yet |
| `make fetch-data` | Download May, June and July 2026 into `data/raw/` (about 200 MB), checked against pinned checksums |
| `make profile` | Profile the raw files into `reports/PROFILE.md` (under a minute) |
| `make down` / `make reset` | Stop the containers / also delete any volume; `data/` is kept |
| `make ps`, `make logs` | Containers and their logs |
| `make lock` | Re-resolve `tools/uv.lock` |

## Working agreement

| Artifact | Written by |
|---|---|
| The question "what protects the meaning?", and the choice to test all six concepts in one lab | Alexis |
| Stripe's format for the money | proposed by Alexis |
| The six concepts, the dataset and the money change | proposed by Claude, accepted by Alexis |
| Protocol Buffers for the encoding | proposed by Claude, chosen by Alexis over Avro |
| The three variants and the candidate decisions | proposed by Claude, not yet accepted |
| Brief 01 | Claude |
| Profile, tools image, this README | Claude |

## Data

| Dataset | Source | Terms | Status |
|---|---|---|---|
| Yellow taxi trip records, 2026-05 to 2026-07, monthly Parquet, 197 MB | [NYC TLC trip record data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) | [derivation-lab's Data section](../derivation-lab/README.md#data) | profiled |

[`ingest/sources.json`](ingest/sources.json) holds the same URLs and checksums as derivation-lab. `make fetch-data` fails if a published file no longer matches. The files are downloaded, never committed. Unlike derivation-lab, this lab removes no rows.

## Layout

```
.
├── compose.yaml, Makefile, .env.example   # the tools container
├── tools/          # the tools image: Dockerfile, pyproject.toml, uv.lock
├── ingest/         # fetch.py, its pinned sources.json, profile.py
├── reports/        # PROFILE.md
├── docs/           # briefs/, findings/
└── data/, logs/    # downloads and scratch output (git-ignored)
```

## Results

- **Whether a trip's money adds up depends on the vendor.** Vendor 1's surcharges are already inside `extra`; vendor 2's rows with every column present almost always add up ([`PROFILE.md`](reports/PROFILE.md), section 1).
- **Empty is not zero:** read as 0, most rows with empty columns come up short, usually by exactly $2.50 ([`PROFILE.md`](reports/PROFILE.md), section 2).
- **The second copies of July show in the pair count,** and not in the row count, the totals or the null rates ([`PROFILE.md`](reports/PROFILE.md), section 3).

## Findings

[`docs/findings/README.md`](docs/findings/README.md): none yet.

## If I came back

- `data/raw/` is git-ignored; `make fetch-data` restores it.
- Next: the decisions that open part B of [brief 01](docs/briefs/BRIEF-01-profile-and-direct-change.md).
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
- NYC TLC, trip record data. <https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page>

## Changelog

- **2026-12-29**: Created: tools image, three pinned months of trips, `PROFILE.md`.
