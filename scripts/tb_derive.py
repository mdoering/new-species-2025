#!/usr/bin/env python3
"""
Turns the raw TreatmentBank responses (tb_fetch.py) into tables.

  python3 -I scripts/tb_derive.py data/raw/tb data/derived [--year 2025]

The raw directory holds the responses tb_fetch.py fetched for one year (its --year); --year only names that year in
the summary. Writes:
  plazi_tb_treatments.tsv  one row per treatment of a 2025 article whose tax.status is a spelling of "new species"
  plazi_tb_species.tsv     one row per distinct species name (genus + species epithet) of those at rank species,
                           with the number of treatments and articles, the GBIF and CoL links and the journals
  plazi_tb_articles.tsv    one row per 2025 article in TreatmentBank: identifiers, GBIF and CLB dataset, upload
                           and publication date, sp. nov. treatments as counted by dioStats and srsStats
  plazi_tb_summary.json    the counts quoted in the report
Standard library only; output is sorted so a rerun is byte for byte identical.
"""
import argparse
import datetime
import gzip
import json
import os
import statistics
from collections import Counter, defaultdict

STRICT = "sp. nov."
# spellings that are only a new species at rank species; "nov.", "n." and "sp." alone are truncated markers
AMBIGUOUS = {"nov.", "n.", "sp."}

TREAT_COLS = [
  ("treatment", "DocUuid"), ("article", "DocArticleUuid"), ("status", "TaxStatus"), ("rank", "TaxRank"),
  ("canonical", None), ("genus", "TaxGenusEpithet"), ("species", "TaxSpeciesEpithet"),
  ("authority", "TaxAuthority"), ("authYear", "TaxAuthYear"), ("verbatimName", "TaxName"),
  ("kingdom", "TaxKingdomEpithet"), ("phylum", "TaxPhylumEpithet"), ("class", "TaxClassEpithet"),
  ("order", "TaxOrderEpithet"), ("family", "TaxFamilyEpithet"),
  ("colId", "TaxColId"), ("gbifTaxonId", "LnkGbifTaxonId"), ("clbTaxonId", "LnkClbTaxonId"),
  ("zooBankId", "LnkZooBankId"), ("treatmentDoi", "LnkDoi"),
  ("articleDoi", "PubLnkArticleDoi"), ("articleGbifKey", "PubLnkArticleGbifId"),
  ("articleClbKey", "PubLnkArticleClbId"), ("issn", "PubLnkIssn"), ("journal", "BibSource"),
  ("pubDate", "BibPubDate"), ("uploadDate", "DocUploadDate"), ("uploadUser", "DocUploadUser"),
]


def load(raw, name):
  with gzip.open(os.path.join(raw, name + ".json.gz"), "rt", encoding="utf-8") as f:
    return json.load(f)["data"]


def cell(v):
  if v is None:
    return ""
  return " ".join(str(v).split())


def write_tsv(path, header, rows):
  with open(path, "w", encoding="utf-8", newline="") as f:
    f.write("\t".join(header) + "\n")
    for r in rows:
      f.write("\t".join(cell(x) for x in r) + "\n")


def canonical(t):
  g, s = (t.get("TaxGenusEpithet") or "").strip(), (t.get("TaxSpeciesEpithet") or "").strip()
  return f"{g} {s}" if g and s else ""


def quartiles(values):
  if len(values) < 4:
    return None
  q = statistics.quantiles(values, n=4)
  return {"n": len(values), "q1": q[0], "median": q[1], "q3": q[2]}


def days(a, b):
  try:
    return (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days
  except ValueError:
    return None


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("raw")
  ap.add_argument("out")
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()
  os.makedirs(args.out, exist_ok=True)
  spellings = json.load(open(os.path.join(args.raw, "status_spellings.json"), encoding="utf-8"))

  treat = {}
  for i in sorted(spellings, key=int):
    for group in ("tax", "name", "ids", "pub", "bib"):
      for r in load(args.raw, f"srs_{group}_{int(i):02d}"):
        treat.setdefault(r["DocUuid"], {}).update(r)
  rows = []
  for uuid in sorted(treat):
    t = treat[uuid]
    rows.append([canonical(t) if k == "canonical" else t.get(src) or "" for k, src in TREAT_COLS])
  write_tsv(os.path.join(args.out, "plazi_tb_treatments.tsv"), [k for k, _ in TREAT_COLS], rows)

  # the species list: rank species, any spelling of "new species"; ambiguous spellings only at rank species anyway
  sp = [t for t in treat.values() if t.get("TaxRank") == "species" and canonical(t)]
  by_name = defaultdict(list)
  for t in sp:
    by_name[canonical(t)].append(t)
  srows = []
  for name in sorted(by_name):
    ts = by_name[name]
    first = min(ts, key=lambda t: (t.get("BibPubDate") or "9999", t["DocUuid"]))
    srows.append([
      name, first.get("TaxAuthority"), first.get("TaxAuthYear") or "", len(ts), len({t["DocArticleUuid"] for t in ts}),
      ";".join(sorted({t["TaxStatus"] for t in ts})),
      first.get("TaxKingdomEpithet"), first.get("TaxPhylumEpithet"), first.get("TaxClassEpithet"),
      first.get("TaxOrderEpithet"), first.get("TaxFamilyEpithet"),
      ";".join(sorted({str(t["LnkGbifTaxonId"]) for t in ts if t.get("LnkGbifTaxonId")})),
      ";".join(sorted({t["TaxColId"] for t in ts if t.get("TaxColId")})),
      ";".join(sorted({t["PubLnkArticleGbifId"] for t in ts if t.get("PubLnkArticleGbifId")})),
      ";".join(sorted({str(t["PubLnkArticleClbId"]) for t in ts if t.get("PubLnkArticleClbId")})),
      ";".join(sorted({t["PubLnkArticleDoi"] for t in ts if t.get("PubLnkArticleDoi")})),
      ";".join(sorted({t["BibSource"] for t in ts if t.get("BibSource")})),
      ";".join(sorted({t["PubLnkIssn"] for t in ts if t.get("PubLnkIssn")})),
      first.get("BibPubDate"), first.get("DocUploadDate"), first["DocUuid"],
    ])
  write_tsv(os.path.join(args.out, "plazi_tb_species.tsv"),
            ["canonical", "authority", "authYear", "treatments", "articles", "statuses", "kingdom", "phylum", "class",
             "order", "family", "gbifTaxonIds", "colIds", "articleGbifKeys", "articleClbKeys", "articleDois",
             "journals", "issns", "firstPubDate", "firstUploadDate", "firstTreatment"], srows)

  # articles: dioStats list of all 2025 articles, with the sp. nov. counts of both endpoints
  arts = {a["DocArticleUuid"]: a for a in load(args.raw, "dio_articles")}
  spnov_dio = {a["DocArticleUuid"]: a.get("ContTreatCount") or 0 for a in load(args.raw, "dio_spnov")}
  spnov_srs = Counter(t["DocArticleUuid"] for t in treat.values() if t.get("TaxStatus") == STRICT)
  spnov_srs_species = Counter(t["DocArticleUuid"] for t in sp)
  cats = defaultdict(list)
  for c in load(args.raw, "dio_cats"):
    if c.get("DocCatsCatName"):
      cats[c["DocArticleUuid"]].append(f"{c['DocCatsCatName']}={c.get('DocCatsValName')}")
  arows = []
  for uuid in sorted(set(arts) | set(spnov_srs) | set(spnov_srs_species)):
    a = arts.get(uuid, {})
    arows.append([uuid, a.get("DocDoi"), a.get("LnkIssn"), a.get("BibSource"), a.get("BibPubDate"),
                  a.get("DocUploadDate"), a.get("DocUploadUser"), a.get("DocGbifId"), a.get("DocClbId") or "",
                  a.get("ContTreatCount"), a.get("ContTreatCountNewName"), spnov_dio.get(uuid, 0),
                  spnov_srs.get(uuid, 0), spnov_srs_species.get(uuid, 0), ";".join(sorted(cats.get(uuid, []))),
                  "" if uuid in arts else "not in dioStats"])
  write_tsv(os.path.join(args.out, "plazi_tb_articles.tsv"),
            ["article", "doi", "issn", "journal", "pubDate", "uploadDate", "uploadUser", "gbifKey", "clbKey",
             "treatments", "treatmentsNewName", "spNovDio", "spNovSrs", "spNovSrsSpecies", "categories", "note"], arows)

  # summary
  with_spnov = [u for u in arts if spnov_dio.get(u)]
  lag = [d for u in {t["DocArticleUuid"] for t in sp}
         for d in [days(arts.get(u, {}).get("BibPubDate") or "", arts.get(u, {}).get("DocUploadDate") or "")]
         if d is not None]
  summary = {
    "treatments_all_spellings": len(treat),
    "treatments_by_status": dict(sorted(Counter(t["TaxStatus"] for t in treat.values()).items())),
    "treatments_by_rank": dict(sorted(Counter(t.get("TaxRank") or "" for t in treat.values()).items())),
    "species_treatments": len(sp),
    "species_treatments_strict": sum(1 for t in sp if t["TaxStatus"] == STRICT),
    "species_names": len(by_name),
    "species_names_strict": len({canonical(t) for t in sp if t["TaxStatus"] == STRICT}),
    "species_names_with_authority": len({(canonical(t), t.get("TaxAuthority")) for t in sp}),
    "species_authYear": dict(sorted(Counter(str(t.get("TaxAuthYear")) for t in sp).items())),
    "species_kingdom_names": dict(Counter(by_name[n][0].get("TaxKingdomEpithet") or "" for n in by_name).most_common()),
    "species_treatments_with_gbif_taxon": sum(1 for t in sp if t.get("LnkGbifTaxonId")),
    "species_treatments_with_article_gbif_dataset": sum(1 for t in sp if t.get("PubLnkArticleGbifId")),
    "species_treatments_with_article_clb_dataset": sum(1 for t in sp if t.get("PubLnkArticleClbId")),
    "species_treatments_with_col_id": sum(1 for t in sp if t.get("TaxColId")),
    "species_names_with_gbif_taxon": sum(1 for ts in by_name.values() if any(t.get("LnkGbifTaxonId") for t in ts)),
    "species_articles": len({t["DocArticleUuid"] for t in sp}),
    "species_journals": len({t["BibSource"] for t in sp if t.get("BibSource")}),
    "species_issns": len({t["PubLnkIssn"] for t in sp if t.get("PubLnkIssn")}),
    f"dio_articles_{args.year}": len(arts),
    "dio_articles_with_spnov": len(with_spnov),
    "dio_spnov_treatments": sum(spnov_dio.values()),
    "dio_articles_with_spnov_and_clb": sum(1 for u in with_spnov if arts[u].get("DocClbId")),
    "dio_articles_with_spnov_and_gbif": sum(1 for u in with_spnov if arts[u].get("DocGbifId")),
    "dio_spnov_treatments_without_clb": sum(spnov_dio[u] for u in with_spnov if not arts[u].get("DocClbId")),
    "srs_articles_not_in_dio": sum(1 for u in spnov_srs if u not in arts),
    "upload_lag_days_species_articles": quartiles(lag),
    "upload_users_species_treatments": dict(Counter(t.get("DocUploadUser") or "" for t in sp).most_common()),
  }
  with open(os.path.join(args.out, "plazi_tb_summary.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=1, ensure_ascii=False, sort_keys=False)
    f.write("\n")
  print(json.dumps(summary, indent=1, ensure_ascii=False))


if __name__ == "__main__":
  main()
