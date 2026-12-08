#!/usr/bin/env python3
"""
Fetches what the clean species and journal lists (scripts/lists.py) need beyond data/raw: full Crossref records
for the DOIs of the 2025 species, and IPNI's publication record behind each botanical journal abbreviation.

  python3 -I scripts/lists_fetch.py --names data/derived/col_2025_names.tsv \
      --union data/derived/union_2025_names.tsv --plazi data/derived/plazi_2025_names.tsv --out data/raw/lists

crossref_full.jsonl.gz  one Crossref record per DOI (authors, title, container, volume, issue, pages, ISSN, ISBN,
                        type, dates); DOIs Crossref does not know are recorded with found=false.
crossref_journals.jsonl.gz
                        Crossref's journal register searched for every journal title the lists still have without
                        ISSN (data/lists/journals_2025.tsv of the previous run) and for the titles of the review
                        file: up to five candidates per title; lists.py accepts one only if its title matches.
ipni.jsonl.gz           per botanical citation abbreviation without ISSN or DOI ("Austral. Orchid Res."): the
                        IPNI name record of one of its species and the publication IPNI links it to (abbreviation,
                        title, ISSN). Up to three species are tried per abbreviation.
wikidata_journals.jsonl.gz
                        the same titles looked up in Wikidata (SPARQL): items with an ISSN (P236) whose label or
                        alias, or ISO 4 abbreviation (P1160), is the title exactly; with their ISSNs and title (P1476).
nlm_journals.txt.gz     NLM's list of the journals in PubMed (MedAbbr, ISO abbreviation, title, print and online ISSN),
                        https://ftp.ncbi.nlm.nih.gov/pubmed/J_Medline.txt: LPSN cites bacterial names with PubMed
                        abbreviations ("Int J Syst Evol Microbiol"). Fetched once; delete it to refresh.
Cached: a rerun asks only for what is missing. Standard library only.
"""
import argparse
import csv
import gzip
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = "new-species-2025-verification/1.0 (stdlib urllib)"
NLM = "https://ftp.ncbi.nlm.nih.gov/pubmed/J_Medline.txt"
WDQS = "https://query.wikidata.org/sparql"
LANGS = ("en", "mul", "de", "fr", "es", "it")
CROSSREF = "https://api.crossref.org/works"
IPNI = "https://www.ipni.org/api/1/search"
SELECT = ("DOI,type,title,author,editor,container-title,short-container-title,ISSN,issn-type,ISBN,publisher,volume,"
          "issue,page,article-number,issued,published-online,published-print")
BATCH = 40
PLANTS = {"angiosperms", "gymnosperms", "pteridophytes", "bryophytes", "plants"}
# "Croat. (2025). Aroideana 48(3): 211 (2025)." -> "Aroideana"
BOT_ABBR = re.compile(r"\(\d{4}\)\.\s+(.+?)\s+\d+[A-Za-z]?(?:\([^)]*\))?\s*:")

csv.field_size_limit(2 ** 31 - 1)


def read_tsv(path):
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def norm_doi(doi):
  d = (doi or "").strip().lower()
  for p in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:"):
    if d.startswith(p):
      d = d[len(p):]
  return d if d.startswith("10.") else ""


def get(url, tries=8):
  for i in range(tries):
    try:
      req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
      with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)
    except urllib.error.HTTPError as e:
      print(f"  attempt {i + 1}: HTTP {e.code} {url[:120]}", file=sys.stderr)
      if e.code in (400, 404):
        return None
      if e.code == 429:  # Wikidata throttles: wait as long as it asks
        time.sleep(int(e.headers.get("Retry-After") or 60))
        continue
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
      print(f"  attempt {i + 1}: {e}", file=sys.stderr)
    time.sleep(5 * (i + 1))
  raise SystemExit(f"giving up on {url}")


def load(path, key):
  have = {}
  if os.path.exists(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
      for line in f:
        r = json.loads(line)
        have[r[key]] = r
  return have


def save(path, have):
  with gzip.open(path + ".tmp", "wt", encoding="utf-8") as f:
    for k in sorted(have):
      f.write(json.dumps(have[k], ensure_ascii=False, sort_keys=True) + "\n")
  os.replace(path + ".tmp", path)


def date(item, k):
  parts = ((item.get(k) or {}).get("date-parts") or [[None]])[0]
  return "-".join(str(x) for x in parts if x)


def slim(item):
  people = lambda k: [{"family": a.get("family") or a.get("name") or "", "given": a.get("given") or ""}
                      for a in item.get(k) or []]
  return {"doi": item["DOI"].lower(), "found": True, "type": item.get("type"),
          "title": " ".join((item.get("title") or [""])[0].split()), "authors": people("author"),
          "editors": people("editor"), "container": (item.get("container-title") or [""])[0],
          "short": (item.get("short-container-title") or [""])[0], "issn": item.get("ISSN") or [],
          "issnTypes": item.get("issn-type") or [], "isbn": item.get("ISBN") or [], "publisher": item.get("publisher"),
          "volume": item.get("volume") or "", "issue": item.get("issue") or "", "page": item.get("page") or "",
          "articleNumber": item.get("article-number") or "", "issued": date(item, "issued"),
          "online": date(item, "published-online"), "print": date(item, "published-print")}


def fetch_crossref(dois, path):
  have = load(path, "doi")
  todo = sorted(d for d in dois if d not in have)
  print(f"crossref: {len(dois)} DOIs, {len(todo)} to fetch", file=sys.stderr)
  for i in range(0, len(todo), BATCH):
    batch = todo[i:i + BATCH]
    flt = ",".join("doi:" + d for d in batch)
    url = f"{CROSSREF}?filter={urllib.parse.quote(flt, safe=':,/')}&rows={BATCH}&select={SELECT}"
    res = get(url)
    items = (res or {}).get("message", {}).get("items", [])
    found = {it["DOI"].lower(): slim(it) for it in items}
    for d in batch:
      have[d] = found.get(d) or {"doi": d, "found": False}
    if i // BATCH % 10 == 9:
      save(path, have)
    time.sleep(1)
  save(path, have)
  return have


def fetch_ipni(abbr_names, path):
  have = load(path, "abbreviation")
  todo = sorted(a for a in abbr_names if a not in have)
  print(f"ipni: {len(abbr_names)} abbreviations, {len(todo)} to fetch", file=sys.stderr)
  for n, abbr in enumerate(todo):
    rec = {"abbreviation": abbr, "found": False, "tried": []}
    for name in abbr_names[abbr][:3]:
      rec["tried"].append(name)
      res = get(f"{IPNI}?{urllib.parse.urlencode({'q': name, 'perPage': 10})}") or {}
      for r in res.get("results") or []:
        pub = r.get("linkedPublication")
        if r.get("recordType") == "citation" and r.get("name") == name and pub:
          rec.update(found=True, name=name, ipniId=r.get("id"), publication={
            k: pub.get(k) for k in ("id", "abbreviation", "title", "issn", "date", "remarks")})
          break
      time.sleep(0.3)
      if rec["found"]:
        break
    have[abbr] = rec
    if n % 25 == 24:
      save(path, have)
  save(path, have)
  return have


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  for a in ("--names", "--union", "--plazi", "--out"):
    ap.add_argument(a, required=True)
  ap.add_argument("--journals", help="journals_2025.tsv of a previous lists.py run: titles without ISSN to search")
  ap.add_argument("--review", help="journal_review.tsv: its titles are searched too")
  args = ap.parse_args()
  os.makedirs(args.out, exist_ok=True)
  names = {r["ID"]: r for r in read_tsv(args.names)}
  plazi = read_tsv(args.plazi)
  dois = {norm_doi(n["referenceDoi"]) for n in names.values()}
  # DOIs written into COL's citation text ("10.3114/persoonia.2025.54.10", "https://doi.org/...")
  for n in names.values():
    if not n["referenceDoi"]:
      m = re.search(r"\b(10\.\d{4,9}/[^\s,;]+)", n["referenceCitation"])
      if m:
        dois.add(norm_doi(m.group(1).rstrip(".")))
  for p in plazi:
    dois |= {norm_doi(d) for d in p["articleDois"].split(";")}
  dois.discard("")
  fetch_crossref(dois, os.path.join(args.out, "crossref_full.jsonl.gz"))

  abbr_names = {}
  for n in sorted(names.values(), key=lambda n: n["scientificName"]):
    if n["taxGroup"] in PLANTS and not n["referenceDoi"] and not n["referenceIssn"]:
      m = BOT_ABBR.search(n["referenceCitation"])
      if m:
        abbr_names.setdefault(m.group(1).strip(), []).append(n["scientificName"])
  fetch_ipni(abbr_names, os.path.join(args.out, "ipni.jsonl.gz"))

  queries = set()
  if args.journals and os.path.exists(args.journals):
    queries |= {r["title"] for r in read_tsv(args.journals) if r["type"] != "monograph" and not r["issn"]}
  if args.review and os.path.exists(args.review):
    queries |= {r["title"] for r in read_tsv(args.review) if r["title"] and r["type"] in ("journal", "series")}
  fetch_journals(sorted(q for q in queries if q.strip()), os.path.join(args.out, "crossref_journals.jsonl.gz"))
  fetch_wikidata(sorted(q for q in queries if q.strip()), os.path.join(args.out, "wikidata_journals.jsonl.gz"))

  nlm = os.path.join(args.out, "nlm_journals.txt.gz")
  if not os.path.exists(nlm):
    req = urllib.request.Request(NLM, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(nlm + ".part", "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
      f.write(r.read())
    os.replace(nlm + ".part", nlm)
  print(f"nlm journals: {nlm}", file=sys.stderr)


def fetch_journals(queries, path):
  have = load(path, "query")
  todo = [q for q in queries if q not in have]
  print(f"crossref journals: {len(queries)} titles, {len(todo)} to search", file=sys.stderr)
  for n, q in enumerate(todo):
    res = get(f"https://api.crossref.org/journals?{urllib.parse.urlencode({'query': q, 'rows': 5})}") or {}
    items = res.get("message", {}).get("items", [])
    have[q] = {"query": q, "items": [{"title": i.get("title"), "issn": i.get("ISSN") or [],
                                      "issnTypes": i.get("issn-type") or [], "publisher": i.get("publisher")}
                                     for i in items]}
    if n % 25 == 24:
      save(path, have)
    time.sleep(0.5)
  save(path, have)


def fetch_wikidata(queries, path):
  """Wikidata items with an ISSN (P236) whose label or alias in one of LANGS, or ISO 4 abbreviation (P1160), is the
  title exactly (as given, with and without a final full stop). One SPARQL query per 10 titles."""
  have = load(path, "query")
  todo = [q for q in queries if q not in have]
  print(f"wikidata journals: {len(queries)} titles, {len(todo)} to search", file=sys.stderr)
  esc = lambda x: x.replace("\\", "\\\\").replace('"', '\\"')
  for start in range(0, len(todo), 10):
    batch = todo[start:start + 10]
    pairs = sorted({(q, v) for q in batch for v in (q, q.rstrip(".") , q.rstrip(".") + ".") if v.strip(". ")})
    labels = " ".join(f'("{esc(q)}" "{esc(v)}" "{esc(v)}"@{lang})' for q, v in pairs for lang in LANGS)
    plain = " ".join(f'("{esc(q)}" "{esc(v)}")' for q, v in pairs)
    sparql = f"""SELECT ?q ?v ?how ?item ?issn ?title WHERE {{
  hint:Query hint:optimizer "None" .
  {{ VALUES (?q ?v ?l) {{ {labels} }} {{ ?item rdfs:label ?l }} UNION {{ ?item skos:altLabel ?l }} BIND("label" AS ?how) }}
  UNION {{ VALUES (?q ?v) {{ {plain} }} ?item wdt:P1160 ?v . BIND("iso4" AS ?how) }}
  ?item wdt:P236 ?issn .
  OPTIONAL {{ ?item wdt:P1476 ?title }}
}}"""
    req = urllib.request.Request(WDQS, data=urllib.parse.urlencode({"query": sparql}).encode(),
                                 headers={"User-Agent": UA, "Accept": "application/sparql-results+json"})
    for i in range(5):
      try:
        with urllib.request.urlopen(req, timeout=120) as r:
          res = json.load(r)
        break
      except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
        print(f"  attempt {i + 1}: {e}", file=sys.stderr)
        time.sleep(10 * (i + 1))
    else:
      raise SystemExit("giving up on Wikidata")
    items = {q: {} for q in batch}
    for b in res["results"]["bindings"]:
      q, qid = b["q"]["value"], b["item"]["value"].rsplit("/", 1)[-1]
      it = items[q].setdefault(qid, {"id": qid, "issn": set(), "title": set(), "labels": set(), "aliases": [], "iso4": set()})
      it["issn"].add(b["issn"]["value"])
      if "title" in b:
        it["title"].add(b["title"]["value"])
      it["iso4" if b["how"]["value"] == "iso4" else "labels"].add(b["v"]["value"])
    for q in batch:
      have[q] = {"query": q, "items": [{k: sorted(v) if isinstance(v, set) else v for k, v in it.items()}
                                       for _, it in sorted(items[q].items())]}
    save(path, have)
    print(f"  wikidata {start + len(batch)}/{len(todo)}", file=sys.stderr)
    time.sleep(2)


if __name__ == "__main__":
  main()
