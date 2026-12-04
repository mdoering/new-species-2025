#!/usr/bin/env python3
"""
Looks up the journal (container title, ISSN), type and publication date of every DOI behind a 2025 species.

  python3 -I scripts/crossref_fetch.py data/derived/col_2025_names.tsv data/derived/plazi_tb_articles.tsv \
      data/raw/crossref/works.jsonl.gz

DOIs come from the names file (referenceDoi) and the TreatmentBank article list (doi). Crossref's works endpoint
takes up to 50 DOIs per request as a filter (filter=doi:a,doi:b). DOIs Crossref does not know (DataCite, other
agencies) are recorded with found=false. Cached: a rerun only asks for DOIs not in the output yet. Standard library.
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
import urllib.parse
import urllib.request

API = "https://api.crossref.org/works"
UA = "new-species-2025-verification/1.0 (stdlib urllib)"
BATCH = 40
# only the fields used: full records carry abstracts and reference lists, and big responses break off
SELECT = "DOI,type,container-title,short-container-title,ISSN,issn-type,publisher,issued,published-online,published-print"

csv.field_size_limit(2 ** 31 - 1)


def norm(doi):
  d = (doi or "").strip().lower()
  for p in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:"):
    if d.startswith(p):
      d = d[len(p):]
  return d if d.startswith("10.") else ""


def get(url, tries=5):
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)
    except urllib.error.HTTPError as e:
      print(f"  attempt {i + 1}: HTTP {e.code}", file=sys.stderr)
      if e.code == 400:
        return None
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
      print(f"  attempt {i + 1}: {e}", file=sys.stderr)
    time.sleep(5 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def slim(item):
  issued = (item.get("issued") or {}).get("date-parts") or [[None]]
  online = (item.get("published-online") or {}).get("date-parts") or [[None]]
  printed = (item.get("published-print") or {}).get("date-parts") or [[None]]
  return {"doi": item["DOI"].lower(), "found": True, "type": item.get("type"),
          "container": (item.get("container-title") or [""])[0], "short": (item.get("short-container-title") or [""])[0],
          "issn": item.get("ISSN") or [], "issnTypes": item.get("issn-type") or [], "publisher": item.get("publisher"),
          "issued": "-".join(str(x) for x in issued[0] if x), "online": "-".join(str(x) for x in online[0] if x),
          "print": "-".join(str(x) for x in printed[0] if x)}


def save(path, have):
  with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
    for d in sorted(have):
      f.write(json.dumps(have[d], ensure_ascii=False, sort_keys=True) + "\n")
  os.replace(path + ".tmp", path)


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("names")
  ap.add_argument("articles")
  ap.add_argument("out")
  args = ap.parse_args()
  os.makedirs(os.path.dirname(args.out), exist_ok=True)
  dois = set()
  with open(args.names, encoding="utf-8", newline="") as f:
    dois |= {norm(r["referenceDoi"]) for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}
  with open(args.articles, encoding="utf-8", newline="") as f:
    dois |= {norm(r["doi"]) for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}
  dois.discard("")
  have = {}
  if os.path.exists(args.out):
    with gzip.open(args.out, "rt", encoding="utf-8") as f:
      for line in f:
        r = json.loads(line)
        have[r["doi"]] = r
  todo = sorted(d for d in dois if d not in have and "," not in d)
  print(f"{len(dois):,} DOIs, {len(todo):,} to look up", file=sys.stderr)
  for i in range(0, len(todo), BATCH):
    batch = todo[i:i + BATCH]
    flt = ",".join("doi:" + d for d in batch)
    res = get(f"{API}?" + urllib.parse.urlencode({"filter": flt, "rows": BATCH * 2, "select": SELECT}))
    found = {}
    for item in ((res or {}).get("message") or {}).get("items") or []:
      found[item["DOI"].lower()] = slim(item)
    for d in batch:
      have[d] = found.get(d) or {"doi": d, "found": False}
    if (i // BATCH) % 10 == 0:
      print(f"  {i + len(batch):,} of {len(todo):,}", file=sys.stderr, flush=True)
      save(args.out, have)
    time.sleep(0.5)
  save(args.out, have)
  print(f"fetched {datetime.date.today()}: {sum(1 for r in have.values() if r['found']):,} of {len(have):,} found",
        file=sys.stderr)


if __name__ == "__main__":
  main()
