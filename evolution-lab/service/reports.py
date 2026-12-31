"""Who runs which version now, and is it safe to stop writing the old field?

Every service reports its name, its version and the money fields it reads or
writes: once when it starts, then every INTERVAL seconds. The time is the
database's clock, so services with different clocks can be compared.

    python -m service.reports versions    every report, and how old it is
    python -m service.reports check       pass only if every reader in readers.json reported
                                          within RECENT seconds and reads the new field

The rule is "every known reader reported the new field", not "nobody reported
the old one". Silence is a failure.
"""

import json
import os
import pathlib
import socket
import sys
import threading
import time

import psycopg

INTERVAL, RECENT = 5, 15            # seconds: silent after three missed reports
EXPECTED = pathlib.Path("service/readers.json")


def schema(conn):
    """Create what is missing. The lock lets services start at the same time."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(5)")
        conn.execute(open("postgres/schema.sql").read())


def start(role, name, code):
    """Report now, then from a thread that ends with the process."""
    row = (name, f"{socket.gethostname()}-{os.getpid()}", role, os.environ["SCHEMA"], code.reads if role == "reader" else code.writes)

    def report():
        with psycopg.connect() as conn:
            conn.execute("""INSERT INTO service_reports VALUES (%s, %s, %s, %s, %s, now())
                            ON CONFLICT (name, instance) DO UPDATE SET reported_at = excluded.reported_at""", row)

    def again():
        while True:
            time.sleep(INTERVAL)
            try:
                report()
            except psycopg.Error as e:      # the service goes on; its silence is what the check sees
                print(f"{name}: couldn't report: {e}", file=sys.stderr, flush=True)

    with psycopg.connect(autocommit=True) as conn:
        schema(conn)
    report()
    threading.Thread(target=again, daemon=True).start()


def latest(conn):
    """[(name, role, version, forms, seconds since its last report)], one per running copy."""
    return conn.execute("""SELECT name, role, version, forms, extract(epoch FROM now() - reported_at)::int
                           FROM service_reports ORDER BY role, name, reported_at DESC""").fetchall()


def expected():
    return json.loads(EXPECTED.read_text())["readers"]


def check(conn):
    """[(reader, problem or None)]: every listed reader, then any other reader that reports only the old field."""
    recent = [r for r in latest(conn) if r[1] == "reader" and r[4] <= RECENT]
    out = []
    for name in expected():
        mine = [r for r in recent if r[0] == name]
        old = sorted({r[2] for r in mine if "new" not in r[3]})
        out.append((name, "silent: no recent report" if not mine else f"still on {', '.join(old)}: doesn't read the new field" if old else None))
    for name in sorted({r[0] for r in recent if "new" not in r[3]} - set(expected())):
        out.append((name, "not on the list, and reports that it doesn't read the new field"))
    return out


def main():
    with psycopg.connect(autocommit=True) as conn:
        schema(conn)
        if sys.argv[1:] == ["versions"]:
            print(f"{'service':<20}{'role':<8}{'version':<9}{'money fields':<14}last report")
            for name, role, version, forms, age in latest(conn):
                notes = ["silent"] * (age > RECENT) + ["not on the list"] * (role == "reader" and name not in expected())
                print(f"{name:<20}{role:<8}{version:<9}{forms:<14}{age} s ago{'  ' + ', '.join(notes) if notes else ''}")
            return
        found = check(conn)
    for name, problem in found:
        print(f"  {'FAIL' if problem else 'pass'}  {name}{': ' + problem if problem else ''}")
    failed = any(p for _, p in found)
    print("check-readers: FAIL. Don't stop writing the old field" if failed else "check-readers: pass, for the readers on the list")
    sys.exit(failed)


if __name__ == "__main__":
    main()
