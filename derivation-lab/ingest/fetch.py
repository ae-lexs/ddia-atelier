"""Download the TLC files listed in ingest/sources.json into data/raw/.

The list is pinned: months, sizes and sha256 are committed, so a later clone
gets the same bytes or a clear failure (the TLC does republish past months).
A file already on disk with the right checksum is kept unless FORCE=1.
PIN=1 records the checksums of whatever is downloaded; it is how the list was
made, and how to move the lab to other months.
"""

import datetime
import hashlib
import json
import os
import pathlib
import sys
import urllib.request

RAW = pathlib.Path("data/raw")
SOURCES = pathlib.Path("ingest/sources.json")
UA = {"User-Agent": "derivation-lab/0.1"}


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(url, dest):
    part = dest.with_name(dest.name + ".part")
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
        modified = r.headers["Last-Modified"]
    part.rename(dest)
    return modified


def main():
    force, pin = os.environ.get("FORCE") == "1", os.environ.get("PIN") == "1"
    RAW.mkdir(parents=True, exist_ok=True)
    sources = json.loads(SOURCES.read_text())
    bad = []
    for s in sources["files"]:
        dest = RAW / s["url"].rsplit("/", 1)[1]
        if dest.exists() and not force and not pin and sha256(dest) == s["sha256"]:
            print(f"{dest.name}: on disk, checksum matches")
            continue
        print(f"{dest.name}: downloading", flush=True)
        modified = download(s["url"], dest)
        got = {"bytes": dest.stat().st_size, "sha256": sha256(dest)}
        if pin:
            s |= got | {
                "last_modified": modified,
                "downloaded_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
            }
        elif got["sha256"] != s["sha256"]:
            bad.append(f"{dest.name}: got {got}, expected {s['bytes']} bytes, sha256 {s['sha256']}")
    if pin:
        SOURCES.write_text(json.dumps(sources, indent=2) + "\n")
        print(f"pinned {SOURCES}")
    if bad:
        sys.exit("The published files differ from the pinned ones:\n" + "\n".join(bad))


if __name__ == "__main__":
    main()
