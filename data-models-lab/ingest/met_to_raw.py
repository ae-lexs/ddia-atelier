"""Land MetObjects.csv in Postgres as-is: raw.met_objects, every column text.

Schema on read: column names are the CSV header snake_cased, values are the
CSV's bytes (empty fields stay '' rather than NULL), and the only key is the
load row number, assigned in file order. The table is dropped and reloaded on
every run. Exits non-zero if the table's row count differs from the CSV's
record count.
"""

import csv
import re
import sys

import psycopg
from psycopg import sql

CSV_PATH = "data/raw/MetObjects.csv"


def snake(name):
    return re.sub(r"[^0-9a-z]+", "_", name.lower()).strip("_")


def csv_records(path):
    csv.field_size_limit(sys.maxsize)
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader)
        return header, sum(1 for _ in reader)


def load():
    """Drop and reload raw.met_objects; return (CSV records, table rows)."""
    header, n_csv = csv_records(CSV_PATH)
    cols = [snake(h) for h in header]
    if len(set(cols)) != len(cols):
        sys.exit(f"snake_cased header has duplicates: {cols}")

    table = sql.Identifier("raw", "met_objects")
    col_ids = sql.SQL(", ").join(map(sql.Identifier, cols))
    ddl = sql.SQL("CREATE TABLE {} (load_row bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, {})").format(
        table, sql.SQL(", ").join(sql.SQL("{} text").format(sql.Identifier(c)) for c in cols)
    )
    # HEADER skips the first line (BOM included); FORCE_NOT_NULL keeps empty fields as ''.
    copy = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT csv, HEADER true, FORCE_NOT_NULL *)").format(table, col_ids)

    with psycopg.connect() as conn, conn.cursor() as cur:
        cur.execute("CREATE SCHEMA IF NOT EXISTS raw")
        cur.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(table))
        cur.execute(ddl)
        with open(CSV_PATH, "rb") as f, cur.copy(copy) as cp:
            while block := f.read(1 << 20):
                cp.write(block)
        cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table))
        n_table = cur.fetchone()[0]
    print(f"raw.met_objects: {len(cols)} text columns + load_row")
    return n_csv, n_table


def main():
    n_csv, n_table = load()
    print(f"CSV records: {n_csv:,}  table rows: {n_table:,}  {'MATCH' if n_csv == n_table else 'MISMATCH'}")
    sys.exit(0 if n_csv == n_table else 1)


if __name__ == "__main__":
    main()
