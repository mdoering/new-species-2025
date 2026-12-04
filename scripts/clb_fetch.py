#!/usr/bin/env python3
"""
Fetches what ChecklistBank knows about the release and the Plazi datasets, through the public API.

  python3 -I scripts/clb_fetch.py data/raw/clb --release 317037 \
      --gbif data/raw/gbif/plazi_installation_fetch.json --names data/derived/col_2025_names.tsv

Writes, gzipped:
  - release.json: the release's metadata (alias, DOI, attempt, issued).
  - sectors.tsv.gz: every sector of the release, with mode (merge / attach / union) and subject dataset.
  - publisher_datasets.tsv.gz: every CLB dataset of the publishers that publish through the Plazi installation,
    with GBIF key, import attempt and state. The public search leaves deleted datasets out (SQL b1 has them).
  - source_datasets.tsv.gz: the CLB datasets the names file names as sourceID and the sector subjects that are
    not among the publisher datasets.
  - fetch.json: fetch time, API version and the URLs.
Standard library only, no login: everything read here is public.
"""
import argparse
import csv
import datetime
import gzip
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.checklistbank.org"
UA = "new-species-2025 verification (stdlib urllib)"
DS_FIELDS = ["key", "gbifKey", "gbifPublisherKey", "origin", "type", "attempt", "imported", "lastImportAttempt",
             "lastImportState", "deleted", "issued", "created", "size", "alias", "title"]
SECTOR_FIELDS = ["id", "mode", "subjectDatasetKey", "datasetAttempt", "syncAttempt", "priority", "size", "code",
                 "placeholderRank", "created"]

csv.field_size_limit(2 ** 31 - 1)


def log(msg):
  print(msg, file=sys.stderr, flush=True)


def get(path, tries=4):
  url = path if path.startswith("http") else API + path
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=300) as r:
        return json.load(r)
    except urllib.error.HTTPError as e:
      if e.code in (401, 403, 404):  # private or gone: not readable anonymously
        return None
      log(f"  attempt {i + 1} failed for {url}: HTTP {e.code}")
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
      log(f"  attempt {i + 1} failed for {url}: {e}")
    time.sleep(5 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def paged(path, limit=1000):
  offset = 0
  sep = "&" if "?" in path else "?"
  while True:
    page = get(f"{path}{sep}limit={limit}&offset={offset}") or {}
    res = page.get("result") or []
    yield from res
    offset += limit
    if page.get("last", not res) or not res:
      break


def cell(v):
  if v is None:
    return ""
  return " ".join(str(v).split())


def write(path, fields, rows):
  with gzip.open(path, "wt", encoding="utf-8") as f:
    f.write("\t".join(fields) + "\n")
    for r in rows:
      f.write("\t".join(cell(r.get(k)) for k in fields) + "\n")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("out")
  ap.add_argument("--release", type=int, default=317037)
  ap.add_argument("--gbif", required=True, help="plazi_installation_fetch.json, for the publisher keys")
  ap.add_argument("--names", required=True, help="the COL names file, for its sourceIDs")
  args = ap.parse_args()
  os.makedirs(args.out, exist_ok=True)
  fetched = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
  with urllib.request.urlopen(urllib.request.Request(API + "/version", headers={"User-Agent": UA}), timeout=30) as r:
    version = r.read().decode().strip()

  release = get(f"/dataset/{args.release}")
  with open(os.path.join(args.out, "release.json"), "w", encoding="utf-8") as f:
    json.dump(release, f, indent=1, ensure_ascii=False)

  sectors = list(paged(f"/dataset/{args.release}/sector"))
  log(f"{len(sectors):,} sectors")
  write(os.path.join(args.out, "sectors.tsv.gz"), SECTOR_FIELDS, sorted(sectors, key=lambda s: s["id"]))

  publishers = json.load(open(args.gbif, encoding="utf-8"))["publishers"]
  datasets = {}
  for pk in sorted(publishers):
    n = 0
    for d in paged(f"/dataset?gbifPublisherKey={pk}"):
      datasets[d["key"]] = d
      n += 1
    log(f"{publishers[pk][:40]:<40} {n:,}")
  write(os.path.join(args.out, "publisher_datasets.tsv.gz"), DS_FIELDS, sorted(datasets.values(), key=lambda d: d["key"]))

  with open(args.names, encoding="utf-8", newline="") as f:
    src = {int(r["sourceID"]) for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r["sourceID"]}
  src |= {s["subjectDatasetKey"] for s in sectors if s.get("subjectDatasetKey")}
  missing = sorted(src - set(datasets))
  log(f"{len(missing):,} source datasets outside the publishers, fetching one by one")
  extra, unreadable = [], []
  for i, key in enumerate(missing, 1):
    d = get(f"/dataset/{key}")
    if d:
      extra.append(d)
    else:
      unreadable.append(key)
    if i % 200 == 0:
      log(f"  {i:,}")
  write(os.path.join(args.out, "source_datasets.tsv.gz"), DS_FIELDS, extra)

  with open(os.path.join(args.out, "fetch.json"), "w", encoding="utf-8") as f:
    json.dump({"api": API, "api_version": version, "fetched_utc": fetched, "release": args.release,
               "sectors": len(sectors), "publisher_datasets": len(datasets), "source_datasets": len(extra),
               "unreadable_datasets": unreadable}, f, indent=1)


if __name__ == "__main__":
  main()
