"""The four cases of `make check-readers`, with real readers running. Writes runs/<RUN>/readers.json."""

import json
import os
import pathlib
import subprocess
import sys
import time

import psycopg

from service import few, reports

LISTED = reports.expected()
# case, {listed reader: version, or None if it isn't running}, {reader that runs unlisted and unreported: version}, must the check pass
CASES = [
    ("Every listed reader understands the new field", dict.fromkeys(LISTED, "both"), {}, True),
    ("One is still on version 1", {LISTED[0]: "both", LISTED[1]: "v1"}, {}, False),
    ("One is silent", {LISTED[0]: "both", LISTED[1]: None}, {}, False),
    ("A version 1 reader runs, but isn't on the list and doesn't report", dict.fromkeys(LISTED, "both"), {"forgotten-report": "v1"}, True),
]


def run(name, version, report):
    return subprocess.Popen([sys.executable, "-m", "service.reader", "serve"], stdout=subprocess.DEVNULL,
                            env=os.environ | {"NAME": name, "SCHEMA": version, "REPORT": "on" if report else "off"})


def main():
    out, bad = [], []
    with psycopg.connect(autocommit=True) as conn:
        reports.schema(conn)
        if any(r[4] <= reports.RECENT for r in reports.latest(conn)):
            sys.exit("services are reporting: stop them first (make stop-reader), and wait 15 seconds")
        for case, listed, hidden, must_pass in CASES:
            conn.execute("TRUNCATE service_reports")
            running = [run(n, v, True) for n, v in listed.items() if v] + [run(n, v, False) for n, v in hidden.items()]
            try:
                for _ in range(60):
                    if len(reports.latest(conn)) == sum(v is not None for v in listed.values()):
                        break
                    time.sleep(0.5)
                time.sleep(1)
                p = subprocess.run([sys.executable, "-m", "service.reports", "check"], capture_output=True, text=True)
                alive = all(r.poll() is None for r in running)
            finally:
                for r in running:
                    r.terminate()
                    r.wait()
            ok = alive and p.returncode == (0 if must_pass else 1)
            bad += [] if ok else [case]
            print(f"== {case}\n{p.stdout}{p.stderr}")
            out.append({"case": case, "running": listed | hidden, "must": "pass" if must_pass else "fail",
                        "exit code": p.returncode, "says": p.stdout.strip().splitlines()})
        conn.execute("TRUNCATE service_reports")
    path = pathlib.Path("runs") / os.environ["RUN"]
    path.mkdir(parents=True, exist_ok=True)
    (path / "readers.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"NOT AS EXPECTED: {bad}" if bad else "as expected in all four cases")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
