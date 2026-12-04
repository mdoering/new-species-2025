#!/usr/bin/env python3
"""
Lists every dataset hosted by the GBIF Plazi HTTP installation, the definition of "Plazi" in this study.

  python3 -I scripts/gbif_plazi_datasets.py data/raw/gbif

"Plazi" is everything that goes through TreatmentBank and is published to GBIF from it: the datasets of installation
7ce8aef1-9e92-11dc-8740-b8a03c50a999, whatever organisation publishes them (Plazi.org, European Journal of Taxonomy,
ZooKeys, PhytoKeys, MycoKeys ...). Publisher keys alone would be wrong: ZooKeys and others also publish datasets
that Plazi does not host.

Writes plazi_installation_datasets.tsv.gz (gbif key, publisher key, publisher title, type, title, created,
modified, doi, homepage) and fetch.json with the fetch time and the count GBIF reported. Standard library only.
"""
import argparse
import datetime
import gzip
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://api.gbif.org/v1"
INSTALLATION = "7ce8aef1-9e92-11dc-8740-b8a03c50a999"
UA = "new-species-2025 verification (stdlib urllib)"


def get(url, tries=4):
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
      print(f"  attempt {i + 1} failed for {url}: {e}", file=sys.stderr)
      time.sleep(5 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def clean(s):
  return " ".join((s or "").split())


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("out")
  args = ap.parse_args()
  os.makedirs(args.out, exist_ok=True)
  fetched = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
  rows, offset, count, limit = [], 0, None, 500
  while True:
    page = get(f"{API}/installation/{INSTALLATION}/dataset?limit={limit}&offset={offset}")
    count = page.get("count", count)
    for d in page["results"]:
      rows.append(d)
    offset += limit
    print(f"  {len(rows):,} of {count:,}", file=sys.stderr, flush=True)
    if page.get("endOfRecords") or not page["results"]:
      break
  publishers = {}
  for key in sorted({d.get("publishingOrganizationKey") for d in rows if d.get("publishingOrganizationKey")}):
    publishers[key] = clean(get(f"{API}/organization/{key}").get("title"))
  rows.sort(key=lambda d: d["key"])
  with gzip.open(os.path.join(args.out, "plazi_installation_datasets.tsv.gz"), "wt", encoding="utf-8") as f:
    f.write("gbif_key\tpublisher_key\tpublisher\ttype\ttitle\tcreated\tmodified\tdoi\thomepage\n")
    for d in rows:
      pk = d.get("publishingOrganizationKey") or ""
      f.write("\t".join([d["key"], pk, publishers.get(pk, ""), d.get("type") or "", clean(d.get("title")),
                         (d.get("created") or "")[:19], (d.get("modified") or "")[:19], d.get("doi") or "",
                         clean(d.get("homepage"))]) + "\n")
  with open(os.path.join(args.out, "plazi_installation_fetch.json"), "w", encoding="utf-8") as f:
    json.dump({"installation": INSTALLATION, "fetched_utc": fetched, "gbif_count": count, "rows": len(rows),
               "url": f"{API}/installation/{INSTALLATION}/dataset", "publishers": publishers}, f, indent=1)
  print(f"{len(rows):,} datasets (GBIF says {count:,}), {len(publishers)} publishers", file=sys.stderr)


if __name__ == "__main__":
  main()
