# ADR-001: When a value's meaning or type changes, add a new field, in three steps

- **Status:** Accepted
- **Date:** 2026-12-31
- **Evidence:** [`reports/DIRECT-CHANGE.md`](../reports/DIRECT-CHANGE.md), [`reports/STEPS.md`](../reports/STEPS.md)
- **Environment:** the [README baseline](../README.md#environment-and-baseline), no differences.

## 1. Decision

**When a change alters what a stored value means, or its type, never reuse the field. Add a new one, in three steps:**

1. **Teach the readers.** They understand both fields.
2. **Write both fields. Always:** it is the default, with no exception to decide.
   - The old field is the truth until the check shows that the new one agrees with it. Then the new field becomes the truth.
   - If the two fields disagree, it is a bug. Never pick one of the two.
   - **This lab didn't build or test these two rules.** Its reader takes the new field as soon as it appears, and doesn't compare the two (section 8, risk 1).
3. **Stop writing the old field,** only after the new one has become the truth.

Each step is a release of its own, and can be rolled back alone. `make check-schema` passes before each one.

**When is it safe to take step 3?** When `make check-readers` passes, right before it: every reader on the list reported recently, and reads the new field. **The check is necessary, and it isn't enough.** Step 3 closes the way back for good, so the owner must also accept that version 1 can't come back.

**What can't be undone?** Rolling back the code doesn't roll back the stored records. The way back to the old readers closes at the first record that holds only the new field. Rolling back step 3 stops new records of that kind and leaves the stored ones ([`STEPS.md`](../reports/STEPS.md), section 3).

**When are the old field's number and name reserved?** When no stored record holds a value only there. Until then the old field stays in the readers' schema, which also keeps its number from being reused. Reserving it together with step 3 makes the new reader see every old amount as "not recorded", and `make check-schema` refuses it ([`STEPS.md`](../reports/STEPS.md), section 5).

**Why isn't each release checked against every earlier version?** Because version 1 readers can't read step 3's records, by design: such a check would always refuse step 3. The real risk is a version 1 reader that is still running, and `make check-readers` covers that. In the other direction the check does go all the way back: a new reader is tested on the records of every writer released so far.

## 2. Problem

A taxi trip's money is stored as dollars with a decimal part, and has to become whole cents with a currency. Old and new programs run side by side during a release, and records written before it stay stored. So a new reader meets old records, and an old reader meets new ones.

Made in one jump, all three ways of changing the money broke every such meeting, and no reader raised an error ([`DIRECT-CHANGE.md`](../reports/DIRECT-CHANGE.md), section 1). The report was empty, or off by a factor of 100.

## 3. Theoretical grounding

- **Protocol Buffers identifies a field by its number and a wire type, not by its name or its unit.** The wire type tells an old parser how to skip what it doesn't know. That is why an old reader survives a new field, and why a changed type is read as an absent field here. A changed unit has nothing on the wire to give it away.
- **Compatibility has two directions.** New code reads old data, and old code reads new data. Step 1 gives the first. Step 2 gives the second. Step 3 ends the second.
- **Data that leaves a service should keep one interpretation.** Helland asks for messages that are immutable and *stable*: read the same way wherever and whenever they're opened. A new unit in the same field breaks that. A new field, whose unit is in its definition, keeps it.
- **At most two versions at once.** F1 changes a schema through intermediate states, and its correctness rests on no server being more than one version behind. The steps rest on the same idea: each is safe next to the one before it, not next to every earlier one.

## 4. Genealogy

- **Parallel change,** or expand and contract (Sato, 2014): support both, move the users, remove the old one. The three steps are this pattern, applied to stored records. The difference is that the last phase can't be finished while old records are kept.
- **Prepare, then activate** (Amazon Builders' Library, 2019): first every server learns to read the new format, then servers start to write it. Amazon verifies that every server has the first change before making the second. `make check-readers` is this lab's version of that check. Amazon's two phases don't write both formats.
- **Leases** (F1, 2013): a server that can't renew its lease on the schema stops. That is stronger than this lab's check: F1 stops a server that is behind, and `make check-readers` only reports it.
- **One module per change** (Stripe, 2017): old versions are served by small transformations, each knowing one change. The reader's conversion is one of those.

## 5. Evidence

| Claim | Where |
|---|---|
| In one jump, every variant is read wrongly in both directions, with no error | [`DIRECT-CHANGE.md`](../reports/DIRECT-CHANGE.md), section 1 |
| In steps, no live reader is wrong, in any step, half-moved state or rollback | [`STEPS.md`](../reports/STEPS.md), section 2 |
| The way back closes at the first record with only the new field, with or without step 2 | [`STEPS.md`](../reports/STEPS.md), section 3 |
| Without step 2, live readers are still correct, and the first writer to move closes the way back | [`STEPS.md`](../reports/STEPS.md), section 3 |
| What storage, reading and writing cost | [`STEPS.md`](../reports/STEPS.md), section 4 |
| Which check catches which mistake | [`STEPS.md`](../reports/STEPS.md), section 5 |
| `make check-readers` names a reader that is behind or silent, and misses one that isn't on its list | [`STEPS.md`](../reports/STEPS.md), section 6 |

## 6. Trade-offs: who pays

| Who | Pays | For how long |
|---|---|---|
| The readers | The conversion: slower reads of old records in every session measured. The size of the difference is uncertain | As long as old records are kept |
| Whoever runs the store | Both fields in every record. Afterwards, a record is smaller than an old one | While step 2 lasts |
| The engineer who ships it | Three releases instead of one, and the list of readers to keep up to date | Until step 3; the list, always |
| Everyone | Waiting for the slowest reader. Not measured | Until step 2 can start |
| The writer | No extra time was established | – |

## 7. Alternatives considered

| Alternative | Why not |
|---|---|
| **A. New type in the same field, in one jump** | Every amount is read as "not recorded", in both directions. `buf` does catch it before it ships |
| **B. New unit in the same field, in one jump** | The report is wrong by a factor of 100, and `buf` can't see it: the schema's fields and types don't change |
| **C. New field, in one jump** | The same final form as this decision. Without step 1, no reader understands the other's records |
| **The steps without writing both** | In the lab, the taught readers stayed correct without it. But the first writer to move closed the way back, with half the writers moved a version 1 reader was wrong on every record they had stored, and rolling back didn't help ([`STEPS.md`](../reports/STEPS.md), section 3). It also leaves nothing to compare the new field with, and that comparison is the only check that caught cents in the old field (section 5) |
| **Rewriting every stored record** | Not needed to keep readers correct. It is the only one of these that ends the conversion and lets the old field go. It would be quick at this lab's size (calculated in [`STEPS.md`](../reports/STEPS.md), section 4), and closes the way back for old records too |

**Type changes the encoding allows.** The Protocol Buffers guide lists some as compatible under conditions, and its best practices say to change a type "almost never". An example is `int32` to `int64`, if the rollout is managed with care. The decision is stricter than the guide. The lab tested only `double` to `int64`, which isn't one of them, so the cost of an exception isn't known here.

## 8. Residual risk

1. **The lab's reader doesn't follow the rule on disagreement yet.** From step 1 on, it takes the new field whenever it's there, and it doesn't compare the two. So in the lab the new field was the truth from the first record of step 2. All the records that carried both held equal amounts ([`STEPS.md`](../reports/STEPS.md), section 2), so reading the old one first would have given the same results. A reader that trusts the old field first, and is then switched, probably needs one more release of the readers (not built).
2. **The check that lets the new field become the truth covers the golden records only.** `make check-schema` compares both fields in what the new writer makes of those. The comparison over every stored record ran once, inside the experiment. There is no command for it.
3. **A reader that isn't on the list and doesn't report is invisible to `make check-readers`.** It passes while that reader runs version 1. Keeping the list complete is a person's job.
4. **The check sees names, at one moment.** A copy that went silent is hidden by another copy with the same name, and a reader started after the check isn't seen.
5. **After step 3, nothing checks the records that are stored.** The golden records still catch a wrong unit in a writer's code before it ships. They don't catch wrong values that arrive from the source, and there is no longer a second field to compare with.
6. **Comparing both fields can't catch a mistake that is in both,** such as a source that changes its own unit. Both fields come from the same input (reasoning, not tested).
7. **A meaning can change with no change of ours.** Two vendors already fill the same source column in two ways ([finding](../docs/findings/source-extra-has-two-meanings.md)). No step here would notice.
8. **The steps ran as a sequence of batch writes and reads on one machine.** There was no real deployment, and no message in flight between services.

## References

- Protocol Buffers: [encoding](https://protobuf.dev/programming-guides/encoding/), [updating a message type](https://protobuf.dev/programming-guides/proto3/#updating).
- Protocol Buffers: [best practices](https://protobuf.dev/best-practices/dos-donts/).
- Pat Helland. "Data on the Outside versus Data on the Inside." *CIDR 2005*. <https://www.cidrdb.org/cidr2005/papers/P12.pdf>
- Ian Rae et al. "Online, Asynchronous Schema Change in F1." *PVLDB 2013*. <https://doi.org/10.14778/2536222.2536230>
- Danilo Sato. "Parallel Change." 2014. <https://martinfowler.com/bliki/ParallelChange.html>
- Sandeep Pokkunuri. "Ensuring rollback safety during deployments." Amazon Builders' Library, 2019. <https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments>
- Brandur Leach. "APIs as infrastructure: future-proofing Stripe with versioning." 2017. <https://stripe.com/blog/api-versioning>

## Changelog

- **2026-12-31**: Accepted, with two edits: the truth rule wasn't built or tested here, and `make check-readers` isn't enough for step 3.
- **2026-12-31**: Proposed.
