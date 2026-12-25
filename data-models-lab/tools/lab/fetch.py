"""Download the raw datasets into data/raw/ and record where they came from.

The Met's MetObjects.csv is stored in Git LFS: the repo holds a pointer file
with the object's sha256 and size, and the bytes come from the LFS media URL.
The download is checked against the pointer. The Art Institute of Chicago dump
is one tar.bz2 on S3; it is only downloaded and inventoried, never loaded.

Provenance goes to data/raw/MANIFEST.json. A file already on disk is kept
(and its manifest entry with it) unless FORCE=1.
"""

import datetime
import hashlib
import json
import os
import pathlib
import sys
import urllib.request

RAW = pathlib.Path("data/raw")
MANIFEST = RAW / "MANIFEST.json"
UA = {"User-Agent": "data-models-lab/0.1"}

MET_POINTER = "https://raw.githubusercontent.com/metmuseum/openaccess/master/MetObjects.csv"
MET_MEDIA = "https://media.githubusercontent.com/media/metmuseum/openaccess/master/MetObjects.csv"
MET_COMMITS = "https://api.github.com/repos/metmuseum/openaccess/commits?path=MetObjects.csv&per_page=1"
AIC_DUMP = "https://artic-api-data.s3.amazonaws.com/artic-api-data.tar.bz2"


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60)


def download(url, dest):
    """Stream url to dest; return size, sha256 and the response headers we keep."""
    part = dest.with_name(dest.name + ".part")
    digest, size = hashlib.sha256(), 0
    with get(url) as r, open(part, "wb") as f:
        headers = {k: r.headers[k] for k in ("Last-Modified", "ETag", "Content-Length") if r.headers[k]}
        while chunk := r.read(1 << 20):
            f.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    part.rename(dest)
    return {"bytes": size, "sha256": digest.hexdigest(), "headers": headers}


def fetch_met(force):
    dest = RAW / "MetObjects.csv"
    with get(MET_POINTER) as r:
        pointer = dict(line.split(" ", 1) for line in r.read().decode().splitlines() if line)
    oid = pointer["oid"].removeprefix("sha256:")
    with get(MET_COMMITS) as r:
        commit = json.load(r)[0]
    if dest.exists() and not force:
        print(f"{dest} exists, kept (FORCE=1 to download again)")
        return None
    print(f"downloading {MET_MEDIA} ({int(pointer['size']):,} bytes per LFS pointer)")
    entry = download(MET_MEDIA, dest)
    if entry["sha256"] != oid or entry["bytes"] != int(pointer["size"]):
        sys.exit(f"MetObjects.csv does not match its LFS pointer: {entry} vs {pointer}")
    entry |= {
        "url": MET_MEDIA,
        "lfs_pointer": {"oid": oid, "size": int(pointer["size"])},
        "repo_commit": commit["sha"],
        "repo_commit_date": commit["commit"]["committer"]["date"],
    }
    return entry


def fetch_aic(force):
    dest = RAW / "artic-api-data.tar.bz2"
    if dest.exists() and not force:
        print(f"{dest} exists, kept (FORCE=1 to download again)")
        return None
    print(f"downloading {AIC_DUMP}")
    return download(AIC_DUMP, dest) | {"url": AIC_DUMP}


def main():
    force = os.environ.get("FORCE") == "1"
    RAW.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    for name, fetch in (("MetObjects.csv", fetch_met), ("artic-api-data.tar.bz2", fetch_aic)):
        entry = fetch(force)
        if entry:
            entry["downloaded_at"] = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
            manifest[name] = entry
            print(f"{name}: {entry['bytes']:,} bytes, sha256 {entry['sha256']}")
        elif name not in manifest:
            sys.exit(f"{name} is on disk but not in {MANIFEST}: run with FORCE=1")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {MANIFEST}")


if __name__ == "__main__":
    main()
