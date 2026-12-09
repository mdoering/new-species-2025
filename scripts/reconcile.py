#!/usr/bin/env python3
"""
Reconciles the Plazi (TreatmentBank) new species of 2025 with COL26.11 XR and builds the union list.

  python3 -I scripts/reconcile.py --coldp-zip clb-exports/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b.zip \
      --col-names data/derived/col_2025_names.tsv --tb-species data/derived/plazi_tb_species.tsv \
      --tb-articles data/derived/plazi_tb_articles.tsv --gbif data/raw/gbif/plazi_installation_datasets.tsv.gz \
      --clb data/raw/clb --out data/derived [--year 2025]

--year sets the year of the comparison (default 2025): it replaces 2025 in the classes and file names below, and
2024 and 2026 are then the years before and after it.

Inputs are the extended ColDP export of 317037 (outside the repository, identified by export key and SHA-256 in
the README), the skill's names file, the TreatmentBank tables, the GBIF Plazi installation list and the CLB fetch
(sectors, datasets, cached match API answers in clb/match_317037.jsonl.gz).

Every Plazi species name falls in exactly one class, tried in this order:
  col_2025             the canonical name is among the 2025 species COL counts (the names file)
  col_2025_uncounted   in COL with a 2025 year, but the skill does not count it (recombination, duplicate, status)
  col_2024 / col_2026  in COL, dated one year off (online first versus print)
  col_other_year       in COL with an older year: a homonym, a re-used epithet or a Plazi error
  col_no_year          in COL without any year
  col_other_genus      a later combination in another genus: bracketed or basionym authorship of 2025, a shared author,
                       the same kingdom
  col_spelling         same genus, the epithet differs only in its Latin ending
  col_match            the CLB match API on 317037 finds it (variant spellings, authorship), see the match type
  not_in_col           none of these: Plazi only. A COL 2025 name up to two letters away (same genus, or same epithet
                       in a genus up to two letters away) is noted in the detail as a candidate spelling variant
A reviewed verdict (--review, data/review/plazi_older_names_review.tsv, from reading every treatment) then refines
col_other_year: col_misdated (a 2025 species a COL source gives an older year), homonym (a 2025 species whose name
an older species already has: becomes not_in_col) or, for TreatmentBank errors and unclear cases, a detail.
A second reviewed file (--names-review, data/review/plazi_names_review.tsv, keyed by name and class) decides the
names of the other classes after reading their treatments: treatmentbank_error (tb_error: an old name or not a name),
col_variant (a COL 2025 name spelt differently, the colID given), col_undated (a 2025 species COL holds without a
year or authorship), homonym or not_in_col (Plazi only).
The union holds every COL 2025 name, the Plazi-only names and the col_misdated and col_undated names.
Each COL 2025 name gets a path into COL: plazi (its source dataset is in the Plazi installation), base (a curated
checklist of the base release) or xr_other (another source the XR merges, e.g. ZooBank).

Writes plazi_2025_names.tsv, col_2025_paths.tsv, union_2025_names.tsv, reconcile_summary.json and
plazi_match_requests.tsv (names still to send to the match API; scripts/clb_match.py fetches them).
A reviewed name that is no longer in its class stops the run.
Standard library only; sorted output, so reruns are byte for byte identical.
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import sys
import zipfile
from collections import Counter, defaultdict

csv.field_size_limit(2 ** 31 - 1)
STATUSES = {"accepted", "provisionally accepted", "synonym", "ambiguous synonym"}
HIGHER = {"genus", "family", "order", "class", "phylum", "kingdom"}
YEAR = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")
ENDINGS = re.compile(r"(ensis|ense|iae|ae|us|um|is|os|on|a|e|i)$")
# Plazi classes that are the same species as the COL usage they point to
SAME_SPECIES = ("col_{year}", "col_spelling", "col_match", "col_variant")
# Plazi classes the union adds to COL's 2025 species, with their origin
ORIGIN = {"not_in_col": "Plazi only", "col_misdated": "COL misdated", "col_undated": "COL undated"}
KINGDOM_CODE = {"Animalia": "zoological", "Plantae": "botanical", "Fungi": "botanical", "Chromista": "botanical",
                "Protozoa": "zoological", "Bacteria": "bacterial", "Bacillati": "bacterial", "Archaea": "bacterial",
                "Viruses": "virus"}


def log(msg):
  print(msg, file=sys.stderr, flush=True)


def read_tsv(path):
  op = gzip.open if path.endswith(".gz") else open
  with op(path, "rt", encoding="utf-8", newline="") as f:
    yield from csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)


def write_tsv(path, header, rows):
  with open(path, "w", encoding="utf-8", newline="") as f:
    f.write("\t".join(header) + "\n")
    for r in rows:
      f.write("\t".join("" if r.get(h) is None else " ".join(str(r.get(h)).split()) for h in header) + "\n")


def year_of(s):
  m = YEAR.search(s or "")
  return int(m.group(1)) if m else None


def edits(a, b):
  """Levenshtein distance."""
  if abs(len(a) - len(b)) > 2:
    return 3
  d = list(range(len(b) + 1))
  for i, ca in enumerate(a, 1):
    prev, d[0] = d[0], i
    for j, cb in enumerate(b, 1):
      prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
  return d[-1]


def stem(epithet):
  e = epithet.lower()
  return ENDINGS.sub("", e) if len(e) > 5 else e


def surnames(authority):
  """Lower case surnames of an authorship string, without initials, 'et al.', ex/in and years."""
  s = re.sub(r"\(.*?\)|\d{4}|\bet al\.?|\bex\b|\bin\b|&|,", " ", authority or "")
  return {w.lower() for w in re.findall(r"[^\W\d_][^\s.]{2,}", s) if not w.isupper() or len(w) > 3}


# --------------------------------------------------------------------------------------------------
# COL: one pass over NameUsage.tsv
# --------------------------------------------------------------------------------------------------

def read_col(zip_path, epithets, stems, genera):
  """
  Species and infraspecific usages whose epithet is one of the Plazi epithets (exact or stemmed), and the taxGroup
  and code COL gives each higher taxon name, to place Plazi-only names.
  """
  species = defaultdict(list)        # canonical -> usages
  by_epithet = defaultdict(list)     # epithet -> usages (other genus)
  by_stem = defaultdict(list)        # (genus, stem) -> usages
  higher = defaultdict(Counter)      # (rank, name) -> Counter((taxGroup, code))
  genus_family = defaultdict(Counter)  # genus -> Counter((family, taxGroup, code))
  by_id = {}
  with zipfile.ZipFile(zip_path) as zf:
    f = io.TextIOWrapper(zf.open("NameUsage.tsv"), encoding="utf-8", newline="")
    reader = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
    idx = {h.split(":", 1)[-1]: i for i, h in enumerate(next(reader))}

    def g(row, k):
      i = idx[k]
      return row[i].strip() if i < len(row) else ""

    for n, row in enumerate(reader, 1):
      if n % 1_000_000 == 0:
        log(f"  {n:,} usages read")
      rank, status = g(row, "rank"), g(row, "status")
      if status not in STATUSES:
        continue
      if rank in HIGHER:
        name = g(row, "scientificName")
        higher[(rank, name)][(g(row, "taxGroup"), g(row, "code"))] += 1
        if rank == "genus" and name in genera:
          genus_family[name][(g(row, "family"), g(row, "taxGroup"), g(row, "code"))] += 1
        continue
      if rank != "species":
        continue
      ep = g(row, "specificEpithet")
      if ep not in epithets and stem(ep) not in stems:
        continue
      u = {"ID": g(row, "ID"), "genus": g(row, "genericName"), "epithet": ep, "status": status,
           "scientificName": g(row, "scientificName"), "authorship": g(row, "authorship"),
           "year": year_of(g(row, "combinationAuthorshipYear")) or year_of(g(row, "basionymAuthorshipYear")),
           "basionymYear": year_of(g(row, "basionymAuthorshipYear")), "code": g(row, "code"),
           "taxGroup": g(row, "taxGroup"), "sourceID": g(row, "sourceID"), "merged": g(row, "merged"),
           "kingdom": g(row, "kingdom"), "family": g(row, "family")}
      by_id[u["ID"]] = u
      species[f"{u['genus']} {ep}"].append(u)
      if ep in epithets:
        by_epithet[ep].append(u)
      by_stem[(u["genus"], stem(ep))].append(u)
  return species, by_epithet, by_stem, higher, genus_family, by_id


# --------------------------------------------------------------------------------------------------

def place(p, col_u, genus_family, higher, vocab):
  """taxGroup and code for a Plazi name and the route that gave them."""
  if col_u:
    return col_u.get("taxGroup") or "", col_u.get("code") or "", "COL usage"
  genus, family = p["canonical"].split(" ")[0], p.get("family") or ""
  options = genus_family.get(genus)
  if options:
    same_family = [(k, n) for k, n in options.items() if k[0] == family]
    (fam, grp, code), _ = max(same_family or options.items(), key=lambda kv: (kv[1], kv[0]))
    if grp:
      return grp, code or codes_of(grp, vocab, p), "COL genus" + ("" if same_family or len(options) == 1 else " (homonym, most frequent)")
  for rank in ("family", "order", "class", "phylum", "kingdom"):
    name = p.get(rank) or ""
    c = higher.get((rank, name))
    if c:
      (grp, code), _ = max(c.items(), key=lambda kv: (kv[1], kv[0]))
      if grp:
        return grp, code or codes_of(grp, vocab, p), f"COL {rank}"
  return "", KINGDOM_CODE.get(p.get("kingdom") or "", ""), "none"


def codes_of(group, vocab, p):
  codes = vocab.get(group, {}).get("codes") or []
  if len(codes) == 1:
    return codes[0]
  return KINGDOM_CODE.get(p.get("kingdom") or "", "")


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--coldp-zip", required=True)
  ap.add_argument("--col-names", required=True)
  ap.add_argument("--tb-species", required=True)
  ap.add_argument("--tb-articles", required=True)
  ap.add_argument("--gbif", required=True)
  ap.add_argument("--clb", required=True)
  ap.add_argument("--out", required=True)
  ap.add_argument("--year", type=int, default=2025)
  ap.add_argument("--review", help="reviewed verdicts for col_other_year names (canonical, colID, verdict, note)")
  ap.add_argument("--names-review", help="reviewed verdicts for names of the other classes (canonical, class, colID, "
                                         "verdict, note)")
  args = ap.parse_args()
  Y = args.year
  same_species = tuple(c.format(year=Y) for c in SAME_SPECIES)

  vocab = {g["name"]: g for g in json.load(open(os.path.join(args.clb, "vocab_taxgroup.json"), encoding="utf-8"))}

  # Plazi in GBIF and CLB
  installation = {r["gbif_key"]: r for r in read_tsv(args.gbif)}
  clb_ds = {}
  for name in ("publisher_datasets.tsv.gz", "source_datasets.tsv.gz"):
    for r in read_tsv(os.path.join(args.clb, name)):
      clb_ds[r["key"]] = r
  plazi_clb = {k for k, r in clb_ds.items() if r.get("gbifKey") in installation}
  merge_subjects = {r["subjectDatasetKey"] for r in read_tsv(os.path.join(args.clb, "sectors.tsv.gz")) if r["mode"] == "merge"}
  log(f"{len(installation):,} Plazi installation datasets, {len(plazi_clb):,} of them in CLB, "
      f"{len(merge_subjects):,} merge sector subjects in the XR")

  # COL 2025 names and their path
  col25 = list(read_tsv(args.col_names))
  paths = []
  for r in col25:
    src = r["sourceID"]
    if src in plazi_clb:
      path = "plazi"
    elif r["merged"] == "true":
      path = "xr_other"
    else:
      path = "base"
    ds = clb_ds.get(src, {})
    paths.append({"ID": r["ID"], "path": path, "sourceID": src, "sourceTitle": ds.get("alias") or ds.get("title") or "",
                  "sourceGbifKey": ds.get("gbifKey") or "", "merged": r["merged"]})
  path_by_id = {p["ID"]: p for p in paths}

  # Plazi species
  plazi = list(read_tsv(args.tb_species))
  epithets = {p["canonical"].split(" ", 1)[1] for p in plazi}
  stems = {stem(e) for e in epithets}
  genera = {p["canonical"].split(" ")[0] for p in plazi}
  log("Reading COL NameUsage.tsv ...")
  species, by_epithet, by_stem, higher, genus_family, by_id = read_col(args.coldp_zip, epithets, stems, genera)
  col25_ids = {r["ID"] for r in col25}
  missing_ids = col25_ids - set(by_id)
  # canonical names of the counted COL names, read from the archive (only those sharing an epithet with Plazi)
  col25_canon = defaultdict(list)
  for cid in sorted(col25_ids):
    u = by_id.get(cid)
    if u:
      col25_canon[f"{u['genus']} {u['epithet']}"].append(u)

  review = {}
  if args.review:
    review = {(r["canonical"], r["colID"]): (r["verdict"], r["note"]) for r in read_tsv(args.review)}
  older_reviewed = {canon for canon, _ in review}
  # reviewed verdicts for the other classes (not_in_col, col_no_year, col_match, ...): canonical + class -> verdict
  names_review = {}
  if args.names_review:
    names_review = {(r["canonical"], r["class"]): (r["verdict"], r["colID"], r["note"]) for r in read_tsv(args.names_review)}
  plazi_canon = {p["canonical"] for p in plazi}
  col25_by_id = {r["ID"]: {"ID": r["ID"], "scientificName": r["scientificName"], "authorship": r["authorship"],
                           "year": Y, "status": r["status"], "code": r["code"], "taxGroup": r["taxGroup"]}
                 for r in col25}
  col25_genus = defaultdict(list)
  col25_epithet = defaultdict(list)
  for r in col25:
    parts = r["scientificName"].split()
    u = {"ID": r["ID"], "genus": parts[0], "epithet": parts[-1], "scientificName": r["scientificName"],
         "authorship": r["authorship"]}
    col25_genus[u["genus"]].append(u)
    col25_epithet[u["epithet"]].append(u)

  def col25_near(genus, ep):
    out = [u for u in col25_genus.get(genus, []) if u["epithet"] != ep and edits(u["epithet"], ep) <= 2]
    out += [u for u in col25_epithet.get(ep, []) if u["genus"] != genus and edits(u["genus"], genus) <= 2]
    return out

  names_review_all = dict(names_review)
  match_cache = {}
  mpath = os.path.join(args.clb, "match_317037.jsonl.gz")
  if os.path.exists(mpath):
    with gzip.open(mpath, "rt", encoding="utf-8") as f:
      for line in f:
        m = json.loads(line)
        match_cache[(m["q"]["scientificName"], m["q"]["authorship"])] = m

  # article level: the 2025 TreatmentBank articles with new species, from TreatmentBank to the XR
  clb_by_gbif = {r["gbifKey"]: k for k, r in clb_ds.items() if r.get("gbifKey")}
  art_reach = Counter()
  art_reach_species = Counter()
  for a in read_tsv(args.tb_articles):
    n = int(a["spNovSrsSpecies"] or 0)
    if not n:
      continue
    ck = clb_by_gbif.get(a["gbifKey"]) or (a["clbKey"] if a["clbKey"] in clb_ds else "")
    r = ("1 no GBIF dataset" if not a["gbifKey"] else
         "2 GBIF dataset outside the Plazi installation" if a["gbifKey"] not in installation else
         "3 GBIF dataset not in CLB" if not ck else
         "4 in CLB, no XR merge sector" if ck not in merge_subjects else
         "5 in CLB with XR merge sector")
    art_reach[r] += 1
    art_reach_species[r] += n
  out_rows, requests = [], []
  for p in plazi:
    canon, ep = p["canonical"], p["canonical"].split(" ", 1)[1]
    auth = surnames(p["authority"])
    cls, cu, detail = None, None, ""
    if canon in col25_canon:
      # homonyms or duplicates with other authors: the one sharing an author with Plazi, then the lowest id
      cls, cu = f"col_{Y}", min(col25_canon[canon], key=lambda u: (not (auth & surnames(u["authorship"])), u["ID"]))
    elif canon in species:
      us = species[canon]
      by_year = {u["year"] for u in us}
      if Y in by_year:
        cls, cu = f"col_{Y}_uncounted", next(u for u in us if u["year"] == Y)
        detail = "bracketed or basionym authorship" if cu["authorship"].startswith("(") or cu["basionymYear"] else "other rule"
      elif Y - 1 in by_year or Y + 1 in by_year:
        y = Y - 1 if Y - 1 in by_year else Y + 1
        cls, cu = f"col_{y}", next(u for u in us if u["year"] == y)
      elif any(by_year - {None}):
        cls, cu = "col_other_year", min((u for u in us if u["year"]), key=lambda u: u["year"])
      else:
        cls, cu = "col_no_year", us[0]
    if cls is None:
      # a later combination of the Plazi species: bracketed or basionym authorship of 2025 sharing an author, in the
      # same kingdom. An original combination in another genus is another species with the same epithet.
      other = [u for u in by_epithet.get(ep, []) if u["genus"] != canon.split(" ")[0]
               and (u["authorship"].startswith("(") or u["basionymYear"]) and Y in (u["year"], u["basionymYear"])
               and auth & surnames(u["authorship"]) and (not p["kingdom"] or not u["kingdom"] or p["kingdom"] == u["kingdom"])]
      if other:
        cls, cu = "col_other_genus", other[0]
    if cls is None:
      var = [u for u in by_stem.get((canon.split(" ")[0], stem(ep)), []) if u["epithet"] != ep
             and (u["year"] in (Y - 1, Y, Y + 1, None))]
      if var:
        cls, cu = "col_spelling", var[0]
    if cls is None:
      key = (canon, p["authority"])
      m = match_cache.get(key)
      if m is None:
        requests.append({"scientificName": canon, "authorship": p["authority"]})
      else:
        u = (m.get("r") or {}).get("usage")
        if u and (m["r"].get("type") or "").lower() not in ("none", "") and u.get("rank") == "species":
          cls = "col_match"
          cu = by_id.get(u["id"]) or {"ID": u["id"], "scientificName": u.get("name"), "authorship": u.get("authorship"),
                                       "year": year_of(u.get("authorship")), "code": u.get("code"), "taxGroup": "",
                                       "status": u.get("status")}
          detail = f"{m['r'].get('type')}"
    if cls is None:
      cls = "not_in_col"
      # a COL 2025 name of the same genus whose epithet differs by up to two letters, or of a genus differing by up to
      # two letters with the same epithet, that no Plazi name matched exactly: a candidate spelling variant, decided
      # by hand in the names review
      g0 = canon.split(" ")[0]
      near = sorted((u for u in col25_near(g0, ep) if f"{u['genus']} {u['epithet']}" not in plazi_canon), key=lambda u: u["ID"])
      if near:
        detail = "near " + "; ".join(f"{u['ID']} {u['scientificName']} {u['authorship']}" for u in near)
    if (canon, cls) in names_review:
      verdict, target, note = names_review.pop((canon, cls))
      if verdict == "treatmentbank_error":
        cls, detail, cu = "tb_error", note, cu
      elif verdict == "col_variant":
        cls, detail, cu = "col_variant", note, by_id.get(target) or col25_by_id[target]
      elif verdict == "col_undated":
        cls, detail = "col_undated", note
      elif verdict in ("not_in_col", "homonym"):
        cls, detail, cu = "not_in_col", (("homonym of an older name: " if verdict == "homonym" else "") + note), None
      else:
        detail = verdict + ": " + note
    if cls == "col_other_year" and (canon, cu["ID"]) in review:
      verdict, note = review.pop((canon, cu["ID"]))
      if verdict == "col_misdated":
        cls, detail = "col_misdated", note
      elif verdict == "homonym":
        cls, detail, cu = "not_in_col", "homonym of an older name: " + note, None
      else:
        detail = verdict + ": " + note
    grp, code, route = place(p, cu, genus_family, higher, vocab)
    art_keys = [k for k in (p["articleClbKeys"] or "").split(";") if k]
    gbif_keys = [k for k in (p["articleGbifKeys"] or "").split(";") if k]
    reach = ("no GBIF dataset" if not gbif_keys else
             "GBIF dataset not in CLB" if not any(k in clb_ds for k in art_keys) else
             "in CLB, no XR merge sector" if not any(k in merge_subjects for k in art_keys) else
             "in CLB with XR merge sector")
    out_rows.append({
      "canonical": canon, "authority": p["authority"], "authYear": p["authYear"], "class": cls, "detail": detail,
      "colID": cu["ID"] if cu else "", "colName": cu.get("scientificName") if cu else "",
      "colAuthorship": cu.get("authorship") if cu else "", "colYear": cu.get("year") if cu else "",
      "colStatus": cu.get("status") if cu else "",
      "colPath": path_by_id.get(cu["ID"], {}).get("path", "") if cu else "",
      "taxGroup": grp, "code": code, "placedBy": route,
      "kingdom": p["kingdom"], "order": p["order"], "family": p["family"], "treatments": p["treatments"],
      "articles": p["articles"], "gbifTaxonIds": p["gbifTaxonIds"], "articleGbifKeys": p["articleGbifKeys"],
      "articleClbKeys": p["articleClbKeys"], "reach": reach, "articleDois": p["articleDois"],
      "journals": p["journals"], "issns": p["issns"], "firstPubDate": p["firstPubDate"],
      "firstUploadDate": p["firstUploadDate"], "firstTreatment": p["firstTreatment"]})

  header = ["canonical", "authority", "authYear", "class", "detail", "colID", "colName", "colAuthorship", "colYear",
            "colStatus", "colPath", "taxGroup", "code", "placedBy", "kingdom", "order", "family", "treatments",
            "articles", "gbifTaxonIds", "articleGbifKeys", "articleClbKeys", "reach", "articleDois", "journals",
            "issns", "firstPubDate", "firstUploadDate", "firstTreatment"]
  write_tsv(os.path.join(args.out, f"plazi_{Y}_names.tsv"), header, sorted(out_rows, key=lambda r: r["canonical"]))
  write_tsv(os.path.join(args.out, f"col_{Y}_paths.tsv"), ["ID", "path", "merged", "sourceID", "sourceTitle", "sourceGbifKey"],
            sorted(paths, key=lambda r: r["ID"]))
  write_tsv(os.path.join(args.out, "plazi_match_requests.tsv"), ["scientificName", "authorship"],
            sorted(requests, key=lambda r: (r["scientificName"], r["authorship"])))

  # union: every COL 2025 name, plus the Plazi names COL does not have at all
  plazi_by_col = defaultdict(list)
  for r in out_rows:
    if r["class"] in same_species:
      plazi_by_col[r["colID"]].append(r["canonical"])
  union = []
  for r in col25:
    union.append({"origin": "COL", "name": r["scientificName"], "authorship": r["authorship"], "colID": r["ID"],
                  "plaziTreatment": "", "inPlazi": "yes" if r["ID"] in plazi_by_col else "",
                  "path": path_by_id[r["ID"]]["path"], "taxGroup": r["taxGroup"], "code": r["code"],
                  "journal": r["referenceContainerTitle"], "issn": r["referenceIssn"], "doi": r["referenceDoi"]})
  if review:
    raise SystemExit(f"{len(review)} reviewed names no longer classed col_other_year: {sorted(review)[:5]}")
  if names_review:
    raise SystemExit(f"{len(names_review)} reviewed names no longer in their class: {sorted(names_review)[:5]}")
  for r in out_rows:
    if r["class"] in ORIGIN:
      union.append({"origin": ORIGIN[r["class"]], "name": r["canonical"], "authorship": r["authority"], "colID": "",
                    "plaziTreatment": r["firstTreatment"], "inPlazi": "yes", "path": "", "taxGroup": r["taxGroup"],
                    "code": r["code"], "journal": r["journals"], "issn": r["issns"], "doi": r["articleDois"]})
  write_tsv(os.path.join(args.out, f"union_{Y}_names.tsv"),
            ["origin", "name", "authorship", "colID", "plaziTreatment", "inPlazi", "path", "taxGroup", "code",
             "journal", "issn", "doi"], sorted(union, key=lambda r: (r["origin"], r["name"], r["authorship"], r["colID"])))

  classes = Counter(r["class"] for r in out_rows)
  reviewed = Counter("col_misdated" if r["class"] == "col_misdated" else
                     "homonym" if r["detail"].startswith("homonym") else r["detail"].split(":")[0]
                     for r in out_rows if r["canonical"] in older_reviewed and r["class"] in ("col_misdated", "col_other_year", "not_in_col"))
  reviewed_other = Counter(f"{c} -> {v}" for (_, c), (v, _, _) in names_review_all.items())
  summary = {
    f"col_{Y}": len(col25),
    f"col_{Y}_by_path": dict(sorted(Counter(p["path"] for p in paths).items())),
    f"col_{Y}_ids_without_plazi_epithet": len(missing_ids),
    "plazi_species_names": len(out_rows),
    "plazi_by_class": dict(classes.most_common()),
    "plazi_not_in_col": classes["not_in_col"],
    "reviewed_older_names": dict(sorted(reviewed.items())),
    "reviewed_other_names": dict(sorted(reviewed_other.items())),
    "union": len(union),
    "plazi_reach": dict(Counter(r["reach"] for r in out_rows).most_common()),
    "plazi_not_in_col_by_reach": dict(Counter(r["reach"] for r in out_rows if r["class"] == "not_in_col").most_common()),
    "articles_reach": dict(sorted(art_reach.items())),
    "articles_reach_species_treatments": dict(sorted(art_reach_species.items())),
    "plazi_placed_by": dict(Counter(r["placedBy"] for r in out_rows).most_common()),
    "match_requests_pending": len(requests),
    "plazi_installation_datasets": len(installation),
    "plazi_datasets_in_clb_public": len(plazi_clb),
    "xr_merge_subjects": len(merge_subjects),
  }
  with open(os.path.join(args.out, "reconcile_summary.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=1)
    f.write("\n")
  print(json.dumps(summary, indent=1))


if __name__ == "__main__":
  main()
