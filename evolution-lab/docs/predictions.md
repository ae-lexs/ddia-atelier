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

- **B gets past every shape check: held.** `buf breaking` reports nothing for B in any category. C also gets past two of the four, `WIRE_JSON` and `WIRE`, which the prediction doesn't mention.
- **A is read as empty, both ways: held.** In every record, the total and the fare are read as “not recorded”, by the new reader and by the old one. The parser raises no error.

From brief 02 on, there is no prediction grid: each brief tests one hypothesis, agreed before the run (Alexis, 2026-12-29).
