#!/usr/bin/env python3
"""
The range the COL headline sits in: how the count of 2025 species changes with the counting rules.

  python3 -I scripts/sensitivity.py --coldp-zip clb-exports/a3b25699-....zip \
      --names data/derived/col_2025_names.tsv --skill data/derived/skill --out data/derived [--year 2025]

Variants:
  headline              the skill: species, accepted names and synonyms, original combinations (skill_runs.sh)
  accepted_only         the skill with --accepted-only
  with_infraspecific    the skill with --rank species,infraspecific
  canonical_dedup       the headline names counted once per scientific name, ignoring authorship spelling
  variant_dedup         ... and once per genus, epithet stem (Latin ending) and first author, ignoring subgenus:
                        "Oligobregma weddelliense" and "weddelliensis", "Simulium (Nevermannia) kiliyurense" and
                        "Simulium kiliyurense", spelling variants a source keeps as synonyms
  extant_only           the headline without the names COL flags extinct (fossils; many fossils carry no flag)
  plus_recombined       the headline plus species of 2025 that COL only has in a later combination: bracketed
                        authorship with the year 2025, whose original combination is not among the counted names
                        (same epithet stem, a shared author and the same family). The skill drops these by design.
Writes sensitivity.tsv and recombined_2025.tsv (the names behind plus_recombined). For another --year, its number
replaces 2025. The skill totals are read from the skill's TSV (the row of the year), so a run over several years
serves each of them. Standard library only.
"""
import argparse
import csv
import io
import os
import re
import zipfile

csv.field_size_limit(2 ** 31 - 1)
STATUSES = {"accepted", "provisionally accepted", "synonym", "ambiguous synonym"}
YEAR = re.compile(r"(?<!\d)(20\d\d|1[5-9]\d\d)(?!\d)")
ENDINGS = re.compile(r"(ensis|ense|iae|ae|us|um|is|os|on|a|e|i)$")


def stem(e):
  e = e.lower()
  return ENDINGS.sub("", e) if len(e) > 5 else e


def surnames(a):
  s = re.sub(r"\d{4}|\bet al\.?|\bex\b|\bin\b|&|,|\(|\)", " ", a or "")
  return {w.lower() for w in re.findall(r"[^\W\d_][^\s.]{2,}", s)}


def variant_key(r):
  """Genus, epithet stem and first author: one species under spelling variants of its name."""
  parts = r["scientificName"].split()
  first = re.match(r"\s*([^\W\d_][\w'-]+)", r["authorship"])
  return parts[0], stem(parts[-1]), first.group(1).lower() if first else ""


def skill_total(run_dir, year):
  """The skill's total for the year: the year's row of its TSV."""
  if not os.path.isdir(run_dir):
    return None
  for name in sorted(os.listdir(run_dir)):
    if name.startswith("species-descriptions-") and name.endswith(".tsv"):
      with open(os.path.join(run_dir, name), encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
          if r["year"] == str(year):
            return int(r["total"])
  return None


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--coldp-zip", required=True)
  ap.add_argument("--names", required=True)
  ap.add_argument("--skill", default="data/derived/skill")
  ap.add_argument("--out", required=True)
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()
  Y = str(args.year)

  with open(args.names, encoding="utf-8", newline="") as f:
    counted = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
  originals = {}
  for r in counted:
    ep = r["scientificName"].split()[-1]
    originals.setdefault(stem(ep), []).append((surnames(r["authorship"]), r["family"]))
  counted_ids = {r["ID"] for r in counted}
  extinct = set()

  rec, seen = [], set()
  with zipfile.ZipFile(args.coldp_zip) as zf:
    reader = csv.reader(io.TextIOWrapper(zf.open("NameUsage.tsv"), encoding="utf-8", newline=""), delimiter="\t",
                        quoting=csv.QUOTE_NONE)
    idx = {h.split(":", 1)[-1]: i for i, h in enumerate(next(reader))}

    def g(row, k):
      i = idx[k]
      return row[i].strip() if i < len(row) else ""

    for row in reader:
      if g(row, "rank") != "species" or g(row, "status") not in STATUSES:
        continue
      if g(row, "ID") in counted_ids and g(row, "extinct") == "true":
        extinct.add(g(row, "ID"))
      auth = g(row, "authorship")
      by = g(row, "basionymAuthorshipYear")
      if not by and auth.startswith("("):
        m = re.match(r"\(([^)]*)\)", auth)
        by = m.group(1) if m else ""
      y = YEAR.search(by or "")
      if not y or y.group(1) != Y:
        continue
      key = (g(row, "scientificName"), auth)
      if key in seen:
        continue
      seen.add(key)
      ep = g(row, "specificEpithet")
      basauth = surnames(g(row, "basionymAuthorship") or by)
      has_original = any(basauth & a and fam == g(row, "family") for a, fam in originals.get(stem(ep), []))
      rec.append({"ID": g(row, "ID"), "scientificName": key[0], "authorship": auth, "status": g(row, "status"),
                  "taxGroup": g(row, "taxGroup"), "code": g(row, "code"), "sourceID": g(row, "sourceID"),
                  "merged": g(row, "merged"), "originalCounted": "yes" if has_original else ""})
  rec.sort(key=lambda r: (r["scientificName"], r["authorship"], r["ID"]))
  cols = ["ID", "scientificName", "authorship", "status", "taxGroup", "code", "sourceID", "merged", "originalCounted"]
  with open(os.path.join(args.out, f"recombined_{Y}.tsv"), "w", encoding="utf-8") as f:
    f.write("\t".join(cols) + "\n")
    for r in rec:
      f.write("\t".join(" ".join(r[c].split()) for c in cols) + "\n")

  headline = len(counted)
  extra = sum(1 for r in rec if not r["originalCounted"])
  rows = [
    ("headline", headline, "species; accepted, provisionally accepted, synonyms; original combinations; 317037"),
    ("accepted_only", skill_total(os.path.join(args.skill, "accepted_only"), Y), "skill --accepted-only"),
    ("with_infraspecific", skill_total(os.path.join(args.skill, "with_infraspecific"), Y),
     "skill --rank species,infraspecific"),
    ("canonical_dedup", len({r["scientificName"] for r in counted}), "headline names once per scientific name"),
    ("variant_dedup", len({variant_key(r) for r in counted}),
     "headline names once per genus, epithet stem and first author (spelling variants kept as synonyms)"),
    ("extant_only", headline - len(extinct), f"headline without the {len(extinct)} names COL flags extinct"),
    (f"recombined_{Y}_all", len(rec), f"species with a bracketed {Y} authorship (later combinations of {Y} species)"),
    ("plus_recombined", headline + extra,
     f"headline + {extra} bracketed {Y} species whose original combination is not counted"),
  ]
  with open(os.path.join(args.out, "sensitivity.tsv"), "w", encoding="utf-8") as f:
    f.write("variant\tspecies\trule\n")
    for v, n, rule in rows:
      f.write(f"{v}\t{'' if n is None else n}\t{rule}\n")
  for v, n, rule in rows:
    print(f"{v:<22} {n if n is not None else '-':>8}  {rule}")


if __name__ == "__main__":
  main()
