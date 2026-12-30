"""Time and disk for version 1 and the three variants, from a sample, before loading everything.

Writes and reads a sample in a scratch table with the services' own code, and
scales up. A variant's record is taken to cost what a version 1 record costs.
"""

import importlib.metadata
import json
import os
import pathlib
import subprocess
import sys
import time

import psycopg

from service import reader, source, versions, writer

SAMPLE = 600_000
WRITES, READS = 4, 10      # version 1 and three variants; version 1's records read by 4 readers, each variant's by 2
LIMIT_GB, LIMIT_MIN = 20, 60


def main():
    os.environ["SCHEMA"] = "v1"
    writer.code = code = versions.current()
    total = sum(source.height(m) for m in source.MONTHS)
    with psycopg.connect(autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS estimate")
        conn.execute("CREATE TABLE estimate (record_id text NOT NULL, schema_version smallint NOT NULL, true_at_ny_local timestamp NOT NULL, "
                     "payload bytea NOT NULL, PRIMARY KEY (schema_version, record_id))")
        t = time.perf_counter()
        for o in range(0, SAMPLE, writer.SLICE):
            writer.write((source.MONTHS[0], o, writer.SLICE), "estimate")
        w = time.perf_counter() - t
        t, n, size = time.perf_counter(), 0, 0
        with conn.cursor() as cur:
            for _, _, payload in reader.envelopes(cur, 1, "", "9999", "estimate"):
                code.decode(payload)
                n, size = n + 1, size + len(payload)
        r = time.perf_counter() - t
        disk = conn.execute("SELECT pg_total_relation_size('estimate')").fetchone()[0]
        conn.execute("DROP TABLE estimate")
    assert n == SAMPLE
    scale = total / SAMPLE
    out = {
        "python": sys.version.split()[0], "protobuf": importlib.metadata.version("protobuf"),
        "buf": subprocess.run(["buf", "--version"], capture_output=True, text=True).stdout.strip(),
        "sample_rows": SAMPLE, "rows": total, "payload_bytes_mean": round(size / n, 1), "disk_bytes_per_row": round(disk / n, 1),
        "sample_write_s": round(w, 1), "sample_read_s": round(r, 1),
        "one_version_gb": round(disk * scale / 1e9, 2), "all_versions_gb": round(disk * scale * WRITES / 1e9, 2),
        "all_versions_minutes_one_process": round((w * WRITES + r * READS) * scale / 60, 1),
    }
    pathlib.Path("results").mkdir(exist_ok=True)
    pathlib.Path("results/estimate.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    if out["all_versions_gb"] > LIMIT_GB or out["all_versions_minutes_one_process"] > LIMIT_MIN:
        sys.exit(f"over the limit of {LIMIT_GB} GB or {LIMIT_MIN} minutes")


if __name__ == "__main__":
    main()
