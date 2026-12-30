# Null is not zero: rows without a congestion surcharge are often short by $2.50

**Date:** 2026-12-29. **Status:** the pattern is confirmed in the raw files of May to July 2026; what the missing $2.50 is, is inferred.

**What was found.** `congestion_surcharge` is null in 2,938,598 rows, all with `payment_type` 0 (Flex Fare). If null is read as 0, 62.70% of them come up short by exactly $2.50: the total charged is $2.50 more than the parts that were recorded.

**Evidence**, from [`PROFILE.md`](../../reports/PROFILE.md) section 2:

| Null read as 0 | Rows |
|---|---|
| add up | 285,711 |
| short by exactly $2.50 | 1,842,444 |
| any other difference | 810,443 |

Zero is also a real value in the same column: 762,911 rows record it.

**What it probably means.** $2.50 is the most frequent congestion surcharge where the column is filled in. So in these rows the surcharge was most likely charged, and not recorded. The files don't say so. `Airport_fee` is null in the same rows, and 27.6% of the rows have some other difference that this doesn't explain.

**What it means for this lab.**

- A reader that turns null into 0 reports “no surcharge” for trips that probably paid one, and nothing fails.
- Version 1 keeps the two apart (`optional` in [`trip.proto`](../../schema/v1/trip.proto)), and the report counts “not recorded” in its own column.
- In the grid, a null that is read as 0 counts as a wrong value.
- The report's surcharge total covers only the trips where it was recorded, so it is probably too low.

## References

- Protocol Buffers, field presence. <https://protobuf.dev/programming-guides/field_presence/>
- NYC TLC, yellow trips data dictionary. <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>

## Changelog

- **2026-12-29**: Created.
