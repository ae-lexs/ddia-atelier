"""Postgres's own counters around a window: table, WAL, statements, checkpoints, vacuum."""

import time

import psycopg.rows

TABLE = "core.trips"


def one(conn, sql, *a):
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        return cur.execute(sql, a or None).fetchone()


def load_state(conn):
    return one(conn, "SELECT * FROM core.load_state")


def reset(conn):
    conn.execute("CREATE EXTENSION IF NOT EXISTS pg_stat_statements")
    conn.execute("SELECT pg_stat_statements_reset()")
    conn.execute(f"SELECT pg_stat_reset_single_table_counters('{TABLE}'::regclass)")


def snapshot(conn):
    conn.execute("SELECT pg_stat_clear_snapshot()")
    s = {"lsn": one(conn, "SELECT (pg_current_wal_insert_lsn() - '0/0')::bigint AS b")["b"],
         "wal": one(conn, "SELECT wal_records, wal_fpi, wal_bytes FROM pg_stat_wal"),
         "checkpoints": one(conn, "SELECT num_timed, num_requested, num_done, buffers_written FROM pg_stat_checkpointer"),
         "table": one(conn, "SELECT n_tup_ins, n_tup_upd, n_tup_hot_upd, n_tup_newpage_upd, n_live_tup, n_dead_tup, "
                            "autovacuum_count, total_autovacuum_time, autoanalyze_count, last_autovacuum::text FROM pg_stat_user_tables WHERE relid = %s::regclass", TABLE),
         "size": one(conn, f"SELECT pg_relation_size('{TABLE}') AS heap, pg_relation_size('{TABLE}_pkey') AS pk")}
    s["size"]["dispatcher_index"] = one(conn, "SELECT pg_relation_size(to_regclass('core.trips_in_progress')) AS b")["b"]
    s["size"] |= one(conn, """SELECT pg_relation_size(to_regclass('core.trips_written_at')) AS written_at_index,
                                     pg_relation_size(to_regclass('core.trips_pickup_at')) AS pickup_index,
                                     pg_total_relation_size(to_regclass('core.q2_by_hour_zone')) AS q2_view""")
    s["refreshes"] = one(conn, "SELECT coalesce(sum(calls), 0)::bigint AS calls, coalesce(sum(wal_bytes), 0)::bigint AS wal_bytes, coalesce(round(sum(total_exec_time)), 0)::bigint AS exec_ms "
                               "FROM pg_stat_statements WHERE query ILIKE 'refresh materialized view%'")
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        s["statements"] = {r.pop("kind"): r for r in cur.execute(
            "SELECT CASE WHEN query ILIKE 'insert into core.trips%%' THEN 'insert' ELSE 'update' END AS kind, sum(calls)::bigint AS calls, "
            "round(sum(total_exec_time))::bigint AS exec_ms, sum(wal_records)::bigint AS wal_records, sum(wal_fpi)::bigint AS wal_fpi, sum(wal_bytes)::bigint AS wal_bytes "
            "FROM pg_stat_statements WHERE query ILIKE 'insert into core.trips%%' OR query ILIKE 'update core.trips%%' GROUP BY 1".replace("%%", "%")).fetchall()}
    return s


def diff(a, b):
    """Table counters and statements were reset at the start; the shared ones are subtracted."""
    sub = lambda k: {x: int(b[k][x]) - int(a[k][x]) for x in b[k]}
    return {"wal_bytes": b["lsn"] - a["lsn"], "wal": sub("wal"), "checkpoints": sub("checkpoints"),
            "table": b["table"], "size_before": a["size"], "size_after": b["size"],
            "refreshes": {k: int(v) for k, v in b["refreshes"].items()},
            "statements": {k: {x: int(y) for x, y in v.items()} for k, v in b["statements"].items()}}


def scores(conn):
    """Postgres's own measure of each reason to vacuum or analyze: at 1 or more, the next autovacuum round acts on it."""
    return one(conn, """SELECT round(s.vacuum_score::numeric, 3)::float8 AS dead_rows, round(s.vacuum_insert_score::numeric, 3)::float8 AS inserted_rows,
                               round(s.analyze_score::numeric, 3)::float8 AS analyze, t.n_dead_tup, t.n_ins_since_vacuum, t.n_mod_since_analyze,
                               t.autovacuum_count, t.autoanalyze_count
                        FROM pg_stat_autovacuum_scores s JOIN pg_stat_user_tables t USING (relid) WHERE relid = %s::regclass""", TABLE)


def wait_for_autovacuum(conn):
    t = time.monotonic()
    while one(conn, "SELECT count(*) AS n FROM pg_stat_activity WHERE backend_type = 'autovacuum worker' AND query LIKE %s", f"%{TABLE}%")["n"]:
        time.sleep(.5)
    return round(time.monotonic() - t, 1)


def vacuum(conn):
    """The deferred work: a manual VACUUM, with its time and its WAL."""
    notes = []
    handler = lambda d: notes.append(d.message_primary)
    conn.add_notice_handler(handler)
    lsn, t = one(conn, "SELECT pg_current_wal_insert_lsn()::text AS l")["l"], time.perf_counter()
    conn.execute(f"VACUUM (VERBOSE) {TABLE}")
    took = time.perf_counter() - t
    conn.remove_notice_handler(handler)
    r = one(conn, f"SELECT (pg_current_wal_insert_lsn() - %s::pg_lsn)::bigint AS wal, pg_relation_size('{TABLE}') AS heap, pg_relation_size('{TABLE}_pkey') AS pk", lsn)
    return {"seconds": round(took, 2), "wal_bytes": r["wal"], "heap": r["heap"], "pk": r["pk"], "verbose": notes}
