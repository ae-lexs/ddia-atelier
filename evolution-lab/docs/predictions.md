# Predictions

Written before the measurement that tests them, and not edited afterwards. Outcomes are added below.

**Alexis, 2026-12-29, before any variant was written or run,** in Alexis's words:

> My predictions: the change that gets past every shape check is B, the new unit, because the schema doesn't change at all. For A, I predict a reader sees the fare as empty, both ways, because the tag matches but the bytes are the wrong shape. Mark every other cell as no prediction.

By cell of the grid in [brief 01](briefs/BRIEF-01-profile-and-direct-change.md), part B:

| Variant | Writer → reader | Prediction |
|---|---|---|
| Version 1 | old → old | no prediction |
| A. New type, same field | old → new | the reader sees the fare as empty |
| A | new → old | the reader sees the fare as empty |
| A | new → new | no prediction |
| B. New unit, same type | old → new | no prediction for the cell; B gets past every shape check |
| B | new → old | no prediction for the cell; B gets past every shape check |
| B | new → new | no prediction |
| C. New field | old → new | no prediction |
| C | new → old | no prediction |
| C | new → new | no prediction |

**The rules of the grid, set before the predictions:**

- **Variants.** Each changes all three money fields. A: same field numbers and names, `double` becomes `int64`, in cents. B: still `double`, the value is in cents. C: new `int64` fields with new numbers, plus a currency; the old fields are no longer written.
- **Readers.** Each knows only its own schema and ignores the envelope's version. An absent money field is read as “not recorded” and adds nothing to the total. There are no other checks.
- **Outcomes.** Right: all three values are correct and null stays null. Wrong: the record parses, but any value differs.

## Outcomes

Added on 2026-12-29, after the run. The numbers are in [`reports/DIRECT-CHANGE.md`](../reports/DIRECT-CHANGE.md).

- **B gets past every shape check: held in one direction only.** `buf breaking` reports nothing for B in any category. The golden records do catch it when a new reader opens old records (8 of 9 are read wrongly). When an old reader opens new records, nothing catches it. C also gets past two of `buf`'s four categories, `WIRE_JSON` and `WIRE`, which the prediction doesn't mention.
- **A is read as empty, both ways: held.** In every record, the total and the fare are read as “not recorded”, by the new reader and by the old one. The parser raises no error.

From brief 02 on, there is no prediction grid: each brief tests one hypothesis, agreed before the run (Alexis, 2026-12-29).

**Corrected on 2026-12-30, by Alexis:** the outcome for B said only “held”. It left out that the golden records caught it in one direction.

## Brief 02: one hypothesis

Agreed with Alexis on 2026-12-30, before the steps were written or run. Alexis chose change C for this brief: a new field, both fields written for a while, and the old one no longer written at the end.

> Built in steps, change C keeps every reader correct through every step and every single rollback, and what it costs is extra storage and extra deployments.

One wrong record at any step, or after rolling back any one step, disproves it. The steps are in [brief 02](briefs/BRIEF-02-the-change-in-steps.md). “Wrong” means the same as in the grid above.

**Outcome,** added on 2026-12-30, after the run. The numbers are in [`reports/STEPS.md`](../reports/STEPS.md).

- **Every reader stays correct: held.** 0 records are read wrongly by a live reader, in every step, half-moved state and rollback.
- **It costs extra storage and extra deployments: incomplete.** It costs both, and also the reader's time for as long as old records are kept. (First written with the writer's time as well. The clean clone didn't reproduce that difference, so it was withdrawn the same day.)
