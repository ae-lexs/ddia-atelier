-- =====================================================================
-- Q4. How many works per period (and per culture)
-- No anchor: this is an aggregate over the whole Met collection.
--
-- PREDICTIONS (fill in BEFORE running)
--   joins:                          ?
--   % of works with a period:       ?
--   distinct period values:         ?
--   time (ms):                      ?
--   will "Edo period" appear under more than one spelling? yes / no
--
-- RESULT
--   coverage / distinct values:
--   execution time (cold / warm):
--   spelling variants found:
--   what surprised me:
-- =====================================================================
\timing on
SET search_path = core, raw, public;

-- Q4a. Coverage: how much of the collection can this question even see?
SELECT count(*)                                   AS works,
       count(period)                              AS with_period,
       round(100.0 * count(period) / count(*), 2) AS pct_period,
       count(DISTINCT period)                     AS distinct_periods,
       count(culture)                             AS with_culture,
       count(DISTINCT culture)                    AS distinct_cultures
FROM artwork
WHERE source_id = 'met';

-- Q4b. Top 30 periods
SELECT period, count(*) AS works
FROM artwork
WHERE source_id = 'met' AND period IS NOT NULL
GROUP BY period
ORDER BY works DESC
LIMIT 30;

-- Q4c. String identity check: every spelling that mentions Edo
SELECT period, count(*) AS works
FROM artwork
WHERE source_id = 'met' AND period ILIKE '%edo%'
GROUP BY period
ORDER BY works DESC;

-- Q4d. Same question by century, from the machine-readable years (no labels needed)
SELECT (floor(begin_year / 100.0) * 100)::int AS century_start, count(*) AS works
FROM artwork
WHERE source_id = 'met' AND begin_year IS NOT NULL
GROUP BY 1
ORDER BY 1;
