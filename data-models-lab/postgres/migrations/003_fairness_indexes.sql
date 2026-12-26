-- =====================================================================
-- data-models-lab · Relational model v1, migration 003: fairness indexes
--
-- Q4 groups the Met by period and by century. Mongo indexes {period: 1} and
-- {date.begin: 1}; Neo4j indexes :Artwork(period) and :Artwork(begin_year).
-- Postgres had neither. The fairness rule (docs/README.md): a lookup one store
-- gets from an index, the others get too; the planner decides whether to use
-- it. Same rule as Neo4j's :Party(name) index. Finding:
-- docs/findings/cross-model-consistency.md. The title split is migration 004.
-- =====================================================================

SET search_path = core;

CREATE INDEX artwork_period_idx     ON artwork (period);
CREATE INDEX artwork_begin_year_idx ON artwork (begin_year);
