"""Nine trips to play with: the golden records, in a table of their own. For the walkthrough.

    python -m service.few bytes WRITER          the first trip, encoded: every field, byte by byte
    python -m service.few write WRITER FROM-TO  store some of the nine trips, as this writer does
    python -m service.few read READER           the report, as this reader sees it
    python -m service.few reset                 empty the table, and forget what the services reported

A trip that is written again replaces its earlier record.
"""

import json
import struct
import sys

import psycopg

from service import golden, reports, versions

WIRE = {0: "0, varint", 1: "1, 8 bytes", 2: "2, length + text"}


def trips():
    return json.loads(golden.FILE.read_text())["records"]


def usd(cents):
    return "not recorded" if cents is None else f"{cents / 100:,.2f}"


def varint(data, i):
    value = shift = 0
    while True:
        value |= (data[i] & 127) << shift
        i, shift = i + 1, shift + 7
        if data[i - 1] < 128:
            return value, i


def show_bytes(name):
    """Take the payload apart by hand. Only the fields' names come from the schema."""
    code, first = versions.VERSIONS[name](), trips()[0]
    data = golden.encoded_by(code)[first["record_id"]]
    names = {f.number: f.name for f in code.Trip.DESCRIPTOR.fields}
    print(f"{first['record_id']}, {first['why']}, written by {name}: {len(data)} bytes\n")
    print(f"{'tag':<5}{'field':<7}{'wire type':<18}{'bytes after the tag':<28}{'value':<22}name, from the schema")
    i = 0
    while i < len(data):
        start = i
        tag, i = varint(data, i)
        number, wire = tag >> 3, tag & 7
        body = i
        if wire == 0:
            value, i = varint(data, i)
        elif wire == 1:
            value, i = struct.unpack("<d", data[i:i + 8])[0], i + 8
        else:
            size, i = varint(data, i)
            value, i = data[i:i + size].decode(), i + size
        raw = data[body:i].hex(" ")
        print(f"{data[start:body].hex():<5}{number:<7}{WIRE[wire]:<18}{raw if len(raw) < 27 else raw[:23] + ' …':<28}{value!s:<22}{names[number]}")


def write(conn, name, first, last):
    payloads = golden.encoded_by(versions.VERSIONS[name]())
    some = trips()[first - 1:last]
    for r in some:
        conn.execute("""INSERT INTO few_records VALUES (%s, %s, %s)
                        ON CONFLICT (record_id) DO UPDATE SET writer = excluded.writer, payload = excluded.payload""",
                     (r["record_id"], name, payloads[r["record_id"]]))
    return len(some)


def read(conn, code):
    """(rows, the report's total in cents, the correct total, records read wrongly)"""
    stored = {rid: (w, bytes(p)) for rid, w, p in conn.execute("SELECT * FROM few_records")}
    rows, total, right, wrong = [], 0, 0, 0
    for n, r in enumerate(trips(), 1):
        if r["record_id"] not in stored:
            continue
        writer, payload = stored[r["record_id"]]
        got = code.decode(payload)
        want = tuple(None if x is None else round(float(x) * 100) for x in r["expected"].values())
        rows.append((n, writer, got, got == want, r["why"]))
        total, right, wrong = total + (got[0] or 0), right + (want[0] or 0), wrong + (got != want)
    return rows, total, right, wrong


def main():
    what, *rest = sys.argv[1:]
    if what in ("bytes", "write", "read") and rest[0] not in versions.VERSIONS:
        sys.exit(f"the version must be one of {', '.join(versions.VERSIONS)}, not '{rest[0]}'")
    if what == "bytes":
        return show_bytes(rest[0])
    with psycopg.connect(autocommit=True) as conn:
        reports.schema(conn)
        if what == "reset":
            conn.execute("TRUNCATE few_records, service_reports")
            print("the nine trips' table and the services' reports are empty")
        elif what == "write":
            first, _, last = rest[1].partition("-")
            print(f"stored {write(conn, rest[0], int(first), int(last or first))} trips, written by {rest[0]}")
        elif what == "read":
            rows, total, right, wrong = read(conn, versions.VERSIONS[rest[0]]())
            print(f"{'trip':<6}{'written by':<12}{'total ($)':>14}{'fare ($)':>14}{'surcharge ($)':>15}         what it is")
            for n, writer, got, ok, why in rows:
                print(f"{n:<6}{writer:<12}{usd(got[0]):>14}{usd(got[1]):>14}{usd(got[2]):>15}  {'     ' if ok else 'WRONG'}  {why}")
            print(f"\nreader {rest[0]}: total ${usd(total)}; the correct total is ${usd(right)}; {wrong} of {len(rows)} records read wrongly; no error raised")
        else:
            sys.exit(f"unknown command '{what}'")


if __name__ == "__main__":
    main()
