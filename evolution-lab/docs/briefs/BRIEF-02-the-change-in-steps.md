# Brief 02: DDIA chapter 5 lab, the change in steps

## Context

Brief 01 made the change in one jump and showed what each check misses. This brief makes it safely and prices it. It answers the second half of the lab's question: who pays for keeping every reader correct?

**Hypothesis (agreed with Alexis, 2026-12-30):** built in steps, change C keeps every reader correct through every step and every single rollback, and what it costs is extra storage and extra deployments.

One wrong record at any step, or after rolling back any one step, disproves it. If that happens, stop and show me.

This is the only prediction. Don't ask me for others.

## Record first

- C is chosen for brief 02 by Alexis: a new field, both fields written for a while, and the old one no longer written at the end.
- In `docs/predictions.md`, correct the result for B. `buf` missed it completely, but the golden records caught it when a new reader opened old records. It got past every check in one direction only.

## Part A. One local command for the checks

`make check-schema` runs, and fails on any problem:

1. `buf breaking` against the last released schema, with the category this lab adopts. Say which, and why, using brief 01's results.
2. The golden records in **both** directions: new readers on old records, and old readers on records from the new writer.
3. One rule on the data: where a record carries both fields, the new amount equals the old amount in cents.

Prove that it works: run it against A, B and C from brief 01, and against a writer that puts the wrong unit in one of the two fields. Report which part catches each one.

It runs locally. No CI, and no commit hook.

## Part B. The change in steps

| Step | Readers | Writers |
|---|---|---|
| 0 | version 1 | old field |
| 1. Teach the readers | understand both, prefer the new field, convert the old one | old field |
| 2. Write both | understand both | both fields |
| 3. Stop writing the old field | understand both | new field only |

- Records already stored stay as they are. The reader converts them with one small function that knows only this change.
- In each step, test the moment when only half of the services have moved, and the moment when all have.
- Use all 11,458,193 records, the same report and the same definition of "wrong" as brief 01.

**Rollbacks**

- After each step, roll that step back and read everything again, including the records written in between.
- Then find the point after which going back to version 1 **readers** stops being safe.
- Repeat that last test once without step 2, with writers going straight from the old field to the new one. The difference is what writing both fields buys.

## Part C. What it costs, and who pays

| Cost | Measure | Who pays |
|---|---|---|
| Storage | bytes per record for the old field, both fields, and the new field only; the total if step 2 lasts one month | whoever runs the store |
| Writing | time to write one month, for each of the three | the writer |
| Reading | time to read with and without converting old records | the reader |
| Deployments | how many releases, against one for the direct change | the engineer who ships it |
| Waiting | not measured: it depends on how long the slowest reader takes to upgrade. Say so | everyone |

Timings follow protocol v1, profile A. Sizes are counts and need one run.

Also give the cost of the alternative, rewriting all stored records so that the reader needs no conversion. Calculate it from the write times and label it as calculated.

## Results

`reports/STEPS.md`, with raw output in `runs/<run-id>/`. Lead with whether the hypothesis held.

**Stop here.** Show me the result against the hypothesis, the cost table, and the point where readers can no longer go back.

## Out of scope

- CI, commit hooks, Kafka, a schema registry, and yen.
- Rewriting the stored records, and checks against the history of a metric. If the results show that either is needed, say so.
- The ADR, the walkthrough, the sources table and the practice card. They come next, once the results are in.

## Done when

- `make check-schema` passes on the change in steps, and fails on A, B, C and the wrong unit.
- Every step, half-moved state and rollback has a count of wrong records.
- Each cost has a number, or says why it doesn't.
- A clean clone reproduces `STEPS.md`, apart from timings.
