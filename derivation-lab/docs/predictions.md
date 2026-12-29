# Predictions

Written before the measurement that tests them, and not edited afterwards.

| Date | Prediction | Written by | Tested in |
|---|---|---|---|
| 2026-12-28 | With the dispatcher index (WHERE dropoff_at IS NULL), close to 0% of trip-end updates are HOT. | Alexis, after discussing the mechanism with Claude | brief 02 |
| 2026-12-28 | With only the primary key, at fillfactor 100, the share of trip-end updates that are HOT is near zero. | Alexis. A guess, made after working through the page arithmetic with Claude | brief 01, baseline |
| 2026-12-28 | With only the primary key, at fillfactor 47: no prediction made. | – | brief 01, baseline |
| 2026-12-28 | For the dashboard, the DuckDB copy will be more efficient than the materialized view, because the view is rebuilt in full on every refresh, while the copy only takes in the new trips. | Alexis, after discussing both options with Claude | brief 02, part B |

## Outcomes

Added after the measurements; the predictions above keep their wording.

- **DuckDB copy more efficient than the view** (added 2026-12-28): it held with a 1-minute refresh and no pickup index. With the index and a 4-minute refresh, the calculated costs are about equal ([`reports/OPTIONS.md`](../reports/OPTIONS.md), sections 5 and 6).
