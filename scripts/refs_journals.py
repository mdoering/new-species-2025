#!/usr/bin/env python3
"""
Publications and journals of the 2025 species (union of COL and Plazi).

  python3 -I scripts/refs_journals.py --names data/derived/col_2025_names.tsv \
      --union data/derived/union_2025_names.tsv --plazi data/derived/plazi_2025_names.tsv \
      --tb-articles data/derived/plazi_tb_articles.tsv --crossref data/raw/crossref/works.jsonl.gz --out data/derived \
      [--year 2025]

For another --year, its number replaces 2025 in the file names.
references_2025.tsv  one row per publication describing at least one 2025 species of the union. Identity: the DOI,
                     else the normalised citation of COL's reference, else the Plazi article. Columns: key, citation,
                     doi, journal, issn, type, species, inCol, plaziListed, plaziArticle, colReferenceIDs.
journals_first_pass_2025.tsv
                     a first pass, superseded by data/lists/journals_2025.tsv (scripts/lists.py), kept for
                     comparison. One row per journal: ISSN-L where Crossref gives it, else the first ISSN, else the normalised
                     title. Columns: journal, issn, publications, species, inCol, plaziListed, plaziProcessed (the
                     journal has 2025 articles in TreatmentBank), identifiedBy. Books, chapters and monographs
                     are not journals and are kept as type 'monograph'.
Where the journal comes from, in order: Crossref (by DOI), the COL reference's containerTitle and ISSN, the
TreatmentBank article (by DOI), a known journal title found in the citation, the citation's own journal segment.
Standard library only.
"""
import argparse
import csv
import gzip
import json
import os
import re
from collections import Counter, defaultdict

csv.field_size_limit(2 ** 31 - 1)
MONO_TYPES = {"book", "book-chapter", "monograph", "edited-book", "reference-book", "book-part", "book-section",
              "dissertation", "report"}
VOLUME = re.compile(r"\s+\d+[A-Za-z]?(\s*\([^)]*\))?\s*[:,]\s*[\deA-Za-z]")


def read_tsv(path):
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def norm_doi(doi):
  d = (doi or "").strip().lower()
  for p in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:"):
    if d.startswith(p):
      d = d[len(p):]
  return d if d.startswith("10.") else ""


def norm_title(t):
  t = re.sub(r"[^\w ]", " ", (t or "").lower())
  return " ".join(w for w in t.split() if w not in ("the", "of", "and", "journal", "j", "de", "la", "le"))


def norm_cit(c):
  return re.sub(r"\W+", " ", (c or "").lower()).strip()


def citation_journal(cit, known):
  """The journal of a citation without DOI: a known title just before the volume, else the segment before it."""
  m = None
  for m in VOLUME.finditer(cit or ""):
    pass
  if not m:
    return "", ""
  head = cit[:m.start()].rstrip(" .,")
  words = head.split()
  # the longest known title that ends the head
  for n in range(min(len(words), 12), 0, -1):
    cand = norm_title(" ".join(words[-n:]))
    if cand in known and len(cand) >= 4:
      return known[cand], "known title in citation"
  # botanical style "Austral. Orchid Res. 7: 75 (2025)": the whole head when it has no year
  if not re.search(r"\b(1[89]|20)\d\d\b", head):
    return head, "citation segment"
  # after the author and year: a short remainder is the journal alone ("Jones (2025). Austral. Orchid Res. 7: 75")
  rest = re.split(r"\b(?:1[89]|20)\d\d[a-z]?\)?\.?\s+", head)[-1].strip(" .,")
  if rest and len(rest.split()) <= 6:
    return rest, "citation segment"
  seg = re.split(r"(?<=[a-z\)\]?!])\.\s+(?=[A-Z])", head)[-1]
  return seg.strip(), "citation segment"


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  for a in ("--names", "--union", "--plazi", "--tb-articles", "--crossref", "--out"):
    ap.add_argument(a, required=True)
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()

  cr = {}
  with gzip.open(args.crossref, "rt", encoding="utf-8") as f:
    for line in f:
      r = json.loads(line)
      if r.get("found"):
        cr[r["doi"]] = r
  names = {r["ID"]: r for r in read_tsv(args.names)}
  union = read_tsv(args.union)
  tb = read_tsv(args.tb_articles)
  tb_by_doi = {norm_doi(a["doi"]): a for a in tb if norm_doi(a["doi"])}
  plazi_rows = {r["firstTreatment"]: r for r in read_tsv(args.plazi)}

  # known titles and title -> ISSN, from Crossref, COL references and TreatmentBank
  known, title_issn = {}, defaultdict(Counter)
  for r in cr.values():
    for t in (r.get("container"), r.get("short")):
      if t and r.get("type") == "journal-article":
        known.setdefault(norm_title(t), r["container"])
        if r.get("issn"):
          title_issn[norm_title(t)][issn_l(r)] += 1
  for r in names.values():
    if r["referenceContainerTitle"]:
      known.setdefault(norm_title(r["referenceContainerTitle"]), r["referenceContainerTitle"])
      if r["referenceIssn"]:
        title_issn[norm_title(r["referenceContainerTitle"])][r["referenceIssn"].upper()] += 1
  for a in tb:
    if a["journal"]:
      known.setdefault(norm_title(a["journal"]), a["journal"])
      if a["issn"]:
        title_issn[norm_title(a["journal"])][a["issn"].upper()] += 1
  tb_journals = {norm_title(a["journal"]) for a in tb if a["journal"]} | {a["issn"].upper() for a in tb if a["issn"]}

  pubs = {}
  routes = Counter()

  def pub_for(key, **kw):
    p = pubs.get(key)
    if p is None:
      p = pubs[key] = {"key": key, "species": 0, "inCol": 0, "plaziListed": 0, "colReferenceIDs": set(), **kw}
    return p

  no_ref = Counter()
  for u in union:
    if u["origin"] == "COL":
      n = names[u["colID"]]
      doi = norm_doi(n["referenceDoi"])
      if doi:
        key = "doi:" + doi
      elif n["nameReferenceID"]:
        key = "cit:" + norm_cit(n["referenceCitation"])
      else:
        no_ref["COL"] += 1
        continue
      p = pub_for(key, citation=n["referenceCitation"], doi=doi, container=n["referenceContainerTitle"],
                  issn=n["referenceIssn"].upper(), year=n["referenceIssued"])
      p["colReferenceIDs"].add(n["nameReferenceID"])
      p["inCol"] += 1
    else:
      pr = plazi_rows.get(u["plaziTreatment"], {})
      dois = [norm_doi(d) for d in (pr.get("articleDois") or "").split(";") if norm_doi(d)]
      if dois:
        key, doi = "doi:" + dois[0], dois[0]
      elif pr.get("articleGbifKeys"):
        key, doi = "gbif:" + pr["articleGbifKeys"].split(";")[0], ""
      else:
        key, doi = "treatment:" + u["plaziTreatment"], ""
      p = pub_for(key, citation="", doi=doi, container=(pr.get("journals") or "").split(";")[0],
                  issn=(pr.get("issns") or "").split(";")[0].upper(), year=(pr.get("firstPubDate") or "")[:4])
    p["species"] += 1
    if u["inPlazi"] == "yes":
      p["plaziListed"] += 1

  # one ISSN per journal: Crossref lists print and electronic ISSNs together
  canon = {}
  for r in cr.values():
    for i in r.get("issn") or []:
      canon.setdefault(i.upper(), issn_l(r))

  # journal per publication
  for p in pubs.values():
    c = cr.get(p["doi"]) if p["doi"] else None
    t = tb_by_doi.get(p["doi"]) if p["doi"] else None
    p["plaziArticle"] = t["article"] if t else ""
    if c:
      p["type"] = "monograph" if c.get("type") in MONO_TYPES else ("journal" if c.get("type") == "journal-article" else c.get("type"))
      p["journal"], p["issn"], route = c.get("container") or p["container"], issn_l(c) or p["issn"], "Crossref"
      if p["type"] == "monograph":
        p["journal"] = c.get("container") or ""
    elif p["container"]:
      p["type"], p["journal"], route = "journal", p["container"], "COL containerTitle"
    elif t and t.get("journal"):
      p["type"], p["journal"], p["issn"], route = "journal", t["journal"], t["issn"].upper() or p["issn"], "TreatmentBank"
    else:
      j, route = citation_journal(p["citation"], known)
      p["type"], p["journal"] = ("journal", j) if j else ("unknown", "")
      if not j:
        route = "none"
    if p["type"] == "journal" and not p["issn"]:
      cands = title_issn.get(norm_title(p["journal"]))
      if cands:
        p["issn"] = cands.most_common(1)[0][0]
    p["issn"] = canon.get(p["issn"], p["issn"])
    p["journalKey"] = ("issn:" + p["issn"]) if p["issn"] and p["type"] == "journal" else \
                      ("title:" + norm_title(p["journal"])) if p["journal"] and p["type"] == "journal" else ""
    p["identifiedBy"] = route
    routes[route] += 1

  refs = sorted(pubs.values(), key=lambda p: p["key"])
  with open(os.path.join(args.out, f"references_{args.year}.tsv"), "w", encoding="utf-8") as f:
    cols = ["key", "citation", "doi", "journal", "issn", "type", "year", "species", "inCol", "plaziListed",
            "plaziArticle", "identifiedBy", "colReferenceIDs"]
    f.write("\t".join(cols) + "\n")
    for p in refs:
      row = {**p, "colReferenceIDs": ";".join(sorted(p["colReferenceIDs"]))}
      f.write("\t".join(" ".join(str(row.get(c) or "").split()) for c in cols) + "\n")

  # journals: merge title keys into an ISSN key when the title is known with that ISSN
  jr = defaultdict(lambda: {"titles": Counter(), "issns": set(), "publications": 0, "species": 0, "inCol": 0,
                            "plaziListed": 0, "routes": Counter()})
  for p in refs:
    if not p["journalKey"]:
      continue
    j = jr[p["journalKey"]]
    j["titles"][p["journal"]] += 1
    if p["issn"]:
      j["issns"].add(p["issn"])
    for k in ("species", "inCol", "plaziListed"):
      j[k] += p[k]
    j["publications"] += 1
    j["routes"][p["identifiedBy"]] += 1
  rows = []
  for key, j in jr.items():
    title = j["titles"].most_common(1)[0][0]
    issn = sorted(j["issns"])[0] if j["issns"] else ""
    processed = norm_title(title) in tb_journals or any(i in tb_journals for i in j["issns"])
    rows.append({"journal": title, "issn": issn, "publications": j["publications"], "species": j["species"],
                 "inCol": j["inCol"], "plaziListed": j["plaziListed"], "plaziProcessed": "yes" if processed else "",
                 "identifiedBy": ";".join(r for r, _ in j["routes"].most_common()), "key": key})
  rows.sort(key=lambda r: (-r["species"], r["key"]))
  with open(os.path.join(args.out, f"journals_first_pass_{args.year}.tsv"), "w", encoding="utf-8") as f:
    cols = ["journal", "issn", "publications", "species", "inCol", "plaziListed", "plaziProcessed", "identifiedBy", "key"]
    f.write("\t".join(cols) + "\n")
    for r in rows:
      f.write("\t".join(" ".join(str(r[c]).split()) for c in cols) + "\n")

  types = Counter(p["type"] for p in refs)
  summary = {
    "publications": len(refs), "publications_by_type": dict(types.most_common()),
    "journal_identified_by": dict(routes.most_common()),
    "journals": len(rows),
    "journals_by_issn": sum(1 for r in rows if r["key"].startswith("issn:")),
    "journals_by_title_only": sum(1 for r in rows if r["key"].startswith("title:")),
    "journals_identified_without_citation_parsing": sum(1 for r in rows if r["identifiedBy"].replace(";", "") and
                                                        set(r["identifiedBy"].split(";")) - {"citation segment", "known title in citation"}),
    "journals_plazi_processed": sum(1 for r in rows if r["plaziProcessed"]),
    "species_in_plazi_processed_journals": sum(r["species"] for r in rows if r["plaziProcessed"]),
    "species_in_journals": sum(r["species"] for r in rows),
    "species_without_reference": dict(no_ref),
    "species_in_monographs_or_unknown": sum(p["species"] for p in refs if p["type"] != "journal"),
  }
  with open(os.path.join(args.out, "refs_journals_summary.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=1)
    f.write("\n")
  print(json.dumps(summary, indent=1))


def issn_l(c):
  """The print ISSN if Crossref types it, else the first one: stable per journal."""
  types = {t.get("type"): t.get("value") for t in c.get("issnTypes") or []}
  v = types.get("print") or types.get("electronic") or (c.get("issn") or [""])[0]
  return (v or "").upper()


if __name__ == "__main__":
  main()
