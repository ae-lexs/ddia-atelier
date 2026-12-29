"""The materialized view for Q2: create it, refresh it."""

import pathlib


def create(conn, now):
    conn.execute(pathlib.Path("/lab/copies/q2_view.sql").read_text().replace("{now}", str(now)))


def refresh(conn, now, concurrently=True):
    conn.execute("UPDATE core.replay_clock SET now = %s", (now,))
    conn.execute(f"REFRESH MATERIALIZED VIEW {'CONCURRENTLY ' if concurrently else ''}core.q2_by_hour_zone")
