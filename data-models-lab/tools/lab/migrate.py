"""Apply postgres/migrations/*.sql in file-name order, each once.

public.schema_migrations records what has been applied. Each file runs in its
own transaction on a fresh connection (a file may SET search_path), together
with the row that records it, so a failed file leaves nothing behind.
"""

import pathlib
import time

import psycopg

MIGRATIONS = pathlib.Path("postgres/migrations")


def main():
    with psycopg.connect(autocommit=True) as c:
        c.execute("CREATE TABLE IF NOT EXISTS public.schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        done = {r[0] for r in c.execute("SELECT name FROM public.schema_migrations")}
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            print(f"{f.name}: already applied")
            continue
        t = time.monotonic()
        with psycopg.connect() as c:
            c.execute(f.read_text())
            c.execute("INSERT INTO public.schema_migrations (name) VALUES (%s)", (f.name,))
        print(f"{f.name}: applied in {time.monotonic() - t:.3f} s (connect, run and commit)")


if __name__ == "__main__":
    main()
