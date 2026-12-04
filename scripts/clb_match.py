#!/usr/bin/env python3
"""
Sends the Plazi names reconcile.py could not place to the CLB name match API on COL26.11 XR and caches the answers.

  python3 -I scripts/clb_match.py data/derived/plazi_match_requests.tsv data/raw/clb/match_317037.jsonl.gz

GET /dataset/317037/match/nameusage?scientificName=&authorship=&rank=species. Answers already in the cache are not
asked again; new ones are appended, so reconcile.py can run again without the network. Standard library only.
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

API = "https://api.checklistbank.org"
RELEASE = 317037
UA = "new-species-2025 verification (stdlib urllib)"


def get(url, tries=4):
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)
    except urllib.error.HTTPError as e:
      if e.code in (400, 404):
        return {"error": e.code}
      print(f"  attempt {i + 1} failed: HTTP {e.code}", file=sys.stderr)
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
      print(f"  attempt {i + 1} failed: {e}", file=sys.stderr)
    time.sleep(5 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("requests")
  ap.add_argument("cache")
  args = ap.parse_args()
  done = set()
  lines = []
  if os.path.exists(args.cache):
    with gzip.open(args.cache, "rt", encoding="utf-8") as f:
      for line in f:
        m = json.loads(line)
        done.add((m["q"]["scientificName"], m["q"]["authorship"]))
        lines.append(line.rstrip("\n"))
  with open(args.requests, encoding="utf-8", newline="") as f:
    todo = [r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
            if (r["scientificName"], r["authorship"]) not in done]
  print(f"{len(todo):,} names to match, {len(done):,} cached", file=sys.stderr)
  for i, r in enumerate(todo, 1):
    q = {"scientificName": r["scientificName"], "authorship": r["authorship"], "rank": "species"}
    res = get(f"{API}/dataset/{RELEASE}/match/nameusage?" + urllib.parse.urlencode(q))
    usage = res.get("usage") if isinstance(res, dict) else None
    slim = {"type": res.get("type"), "usage": None if not usage else
            {k: usage.get(k) for k in ("id", "name", "authorship", "rank", "code", "status")}}
    lines.append(json.dumps({"q": q, "r": slim, "fetched": datetime.date.today().isoformat()}, ensure_ascii=False,
                            sort_keys=True))
    if i % 100 == 0:
      print(f"  {i:,}", file=sys.stderr, flush=True)
  lines.sort()
  with gzip.open(args.cache, "wt", encoding="utf-8") as f:
    for line in lines:
      f.write(line + "\n")


if __name__ == "__main__":
  main()
