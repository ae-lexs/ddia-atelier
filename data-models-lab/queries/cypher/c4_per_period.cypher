// =====================================================================
// C4. How many works per period (and per culture)
//     (graph version of q4_per_period.sql: Q4a coverage, Q4b top 30,
//     Q4c Edo spellings, Q4d works per century)
// No anchor: an aggregate over the whole Met collection.
//
// PREDICTIONS (fill in BEFORE running)
//   % of works with a period:       ?
//   distinct period values:         ?
//   db hits:                        ?
//   time (ms):                      ?
//
// RESULT
//   coverage / distinct values:
//   execution time (cold / warm):
//   db hits:
//   what surprised me:
// =====================================================================

// C4a. Coverage
MATCH (n:Artwork) WHERE n.source_id = 'met'
RETURN count(*) AS works, count(n.period) AS with_period,
       round(100.0 * count(n.period) / count(*), 2) AS pct_period,
       count(DISTINCT n.period) AS distinct_periods,
       count(n.culture) AS with_culture, count(DISTINCT n.culture) AS distinct_cultures;

// C4b. Top 30 periods
MATCH (n:Artwork) WHERE n.source_id = 'met' AND n.period IS NOT NULL
RETURN n.period AS period, count(*) AS works
ORDER BY works DESC LIMIT 30;

// C4c. Every spelling of Edo
MATCH (n:Artwork) WHERE n.source_id = 'met' AND toLower(n.period) CONTAINS 'edo'
RETURN n.period AS period, count(*) AS works
ORDER BY works DESC;

// C4d. Works per century
MATCH (n:Artwork) WHERE n.source_id = 'met' AND n.begin_year IS NOT NULL
RETURN toInteger(floor(n.begin_year / 100.0) * 100) AS century_start, count(*) AS works
ORDER BY century_start;
