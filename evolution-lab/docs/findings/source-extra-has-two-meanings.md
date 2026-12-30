# One column, two meanings: vendor 1 includes its surcharges in `extra`

**Date:** 2026-12-29. **Status:** confirmed in the raw files of May to July 2026.

**What was found.** For vendor 1, `extra` already contains `congestion_surcharge`, `Airport_fee` and `cbd_congestion_fee`, which are also published in their own columns. Adding every column counts them twice. For vendor 2, `extra` doesn't contain them.

**Evidence**, from [`PROFILE.md`](../../reports/PROFILE.md) section 1, on rows with all ten money columns present:

- Read as nine separate parts, 188,985 of vendor 1's 1,686,303 rows add up to `total_amount`. Read with the three surcharges inside `extra`, all of them do.
- Vendor 2 adds up as nine separate parts in all but 9,183 rows.

A vendor 1 trip from the profile's samples: `extra` 8.00, `Airport_fee` 2.00, and a total that is 2.00 less than the sum of the parts.

**Why a schema check can't see it.** The column's name and type are the same for both vendors. Only a rule that relates several columns, and that knows the vendor, tells them apart.

**What it means for this lab.**

- “The total equals the sum of its parts” is not a rule for the whole table. It needs one reading per vendor.
- Version 1 doesn't keep `extra`, so its report isn't affected.

**Not checked:** rows with null surcharges, where the parts can't be summed ([the other finding](source-null-is-not-zero.md)), and whether the TLC documents the difference.

## References

- NYC TLC, yellow trips data dictionary. <https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf>

## Changelog

- **2026-12-29**: Created.
