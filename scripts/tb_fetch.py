#!/usr/bin/env python3
"""
Fetches the new species treatments of one year (default 2025) and their articles from the Plazi TreatmentBank
statistics API.

  python3 -I scripts/tb_fetch.py data/raw/tb [--year 2025]

The API (https://tb.plazi.org/GgServer/{srsStats,dioStats}/stats) answers without login. srsStats is one row per
treatment, dioStats one row per article. Every response is written as fetched, gzipped, into the output
directory, and queries.tsv records each query URL with its fetch time. Nothing is derived here: tb_derive.py
turns the raw responses into tables.

Queries:
  - srs_status_facet: treatments of the year per tax.status, to see which spellings of "new species" occur.
  - srs_<group>_<status>: per species-novelty status spelling, one query per field group, each keyed on doc.uuid.
    Field groups are fetched separately because the API groups by every output field: a treatment with two values
    of one field becomes two rows, and keeping groups small keeps that multiplication visible and joinable.
  - dio_articles: every article of the year with its identifiers, links and treatment counts.
  - dio_spnov: per article the number of "sp. nov." treatments (FA-cont.treatCount=count counts only the
    treatments that match the filter; without it every treatment of a matching article is summed).
  - dio_cats: document categories (qcLevel is there, but set on few articles only).
Standard library only.
"""
import argparse
import datetime
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://tb.plazi.org/GgServer"
UA = "new-species-2025 verification (stdlib urllib)"

# spellings of a new species in tax.status, from the 2025 facet (2026-12-04); the facet is saved alongside
SPECIES_NOV = ["sp. nov.", "new species", "n. sp.", "sp. n", "sp.n.", "n.sp.", "sp. n.", "nov.", "n.", "sp."]

SRS_GROUPS = {
  "tax": ["doc.articleUuid", "tax.status", "tax.rank", "tax.authYear", "tax.kingdomEpithet", "tax.phylumEpithet",
          "tax.classEpithet", "tax.orderEpithet", "tax.familyEpithet", "tax.genusEpithet", "tax.speciesEpithet"],
  "name": ["tax.name", "tax.authority", "tax.authName"],
  "ids": ["tax.colId", "lnk.clbTaxonId", "lnk.gbifTaxonId", "lnk.zooBankId", "lnk.doi"],
  "pub": ["pubLnk.articleDoi", "pubLnk.articleGbifId", "pubLnk.articleClbId", "pubLnk.issn"],
  "bib": ["bib.source", "bib.pubDate", "bib.year", "doc.uploadDate", "doc.uploadUser"],
}

DIO_ARTICLE_FIELDS = ["doc.articleUuid", "doc.doi", "doc.gbifId", "doc.clbId", "doc.zooBankId", "doc.uploadDate",
                      "doc.uploadUser", "lnk.issn", "bib.source", "bib.pubDate", "bib.year", "cont.treatCount",
                      "cont.treatCountNewName"]


def log(msg):
  print(msg, file=sys.stderr, flush=True)


def quote(v):
  return '"' + v + '"'


def url_for(endpoint, fields, filters, aggregates=None, count_field="doc.count"):
  # the API separates field names with a literal '+', which urlencode would escape
  out = "+".join([count_field] + fields) if count_field else "+".join(fields)
  parts = [f"outputFields={out}", "groupingFields=" + "+".join(fields)]
  for k, v in filters:
    parts.append(f"FP-{k}=" + urllib.parse.quote(quote(v) if isinstance(v, str) else str(v)))
  for k, v in (aggregates or []):
    parts.append(f"FA-{k}={v}")
  parts.append("format=JSON")
  return f"{BASE}/{endpoint}/stats?" + "&".join(parts)


def fetch(url, tries=4):
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=600) as r:
        body = r.read()
      json.loads(body)
      return body
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
      log(f"  attempt {i + 1} failed: {e}")
      time.sleep(10 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("out")
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()
  os.makedirs(args.out, exist_ok=True)
  year = args.year
  queries = []

  def save(name, url):
    t = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    body = fetch(url)
    with gzip.open(os.path.join(args.out, name + ".json.gz"), "wb") as f:
      f.write(body)
    n = len(json.loads(body).get("data", []))
    queries.append((name, t, n, url))
    log(f"{name}: {n} rows")

  save("srs_status_facet", url_for("srsStats", ["tax.status"], [("bib.year", year)]))
  save("srs_status_rank_facet", url_for("srsStats", ["tax.status", "tax.rank"], [("bib.year", year)]))
  for i, status in enumerate(SPECIES_NOV):
    for group, fields in SRS_GROUPS.items():
      save(f"srs_{group}_{i:02d}", url_for("srsStats", ["doc.uuid"] + fields,
                                           [("bib.year", year), ("tax.status", status)]))
  save("dio_articles", url_for("dioStats", DIO_ARTICLE_FIELDS, [("bib.year", year)]))
  save("dio_spnov", url_for("dioStats", ["doc.articleUuid"], [("bib.year", year), ("treat.status", "sp. nov.")],
                            aggregates=[("cont.treatCount", "count")], count_field="cont.treatCount"))
  save("dio_cats", url_for("dioStats", ["doc.articleUuid", "docCats.catName", "docCats.valName"],
                           [("bib.year", year)]))

  with open(os.path.join(args.out, "queries.tsv"), "w", encoding="utf-8") as f:
    f.write("name\tfetched_utc\trows\turl\n")
    for name, t, n, url in queries:
      f.write(f"{name}\t{t}\t{n}\t{url}\n")
  with open(os.path.join(args.out, "status_spellings.json"), "w", encoding="utf-8") as f:
    json.dump({str(i): s for i, s in enumerate(SPECIES_NOV)}, f, indent=1)


if __name__ == "__main__":
  main()
