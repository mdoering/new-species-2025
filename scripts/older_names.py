#!/usr/bin/env python3
"""
Lists the TreatmentBank names of 2025 marked "sp. nov." that COL26.11 XR knows with an older year, with the verdict
from reading each treatment (data/review/plazi_older_names_review.tsv) and a link to the treatment.

  python3 -I scripts/older_names.py data/derived/plazi_2025_names.tsv data/review/plazi_older_names_review.tsv \
      data/derived/plazi_older_names.tsv

Verdicts: treatmentbank_error (an "n. sp." in quoted older text tagged as new, reported as plazi/community#591),
col_misdated (a 2025 species a COL source dates earlier), homonym (a 2025 species whose name an older species
already has), unclear. Standard library only.
"""
import csv
import sys

csv.field_size_limit(2 ** 31 - 1)
COLS = ["canonical", "authority", "verdict", "class", "colID", "colName", "colAuthorship", "colYear", "colStatus",
        "journals", "articleDois", "treatment", "note"]


def read(path):
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def main():
  names, review, dst = sys.argv[1], sys.argv[2], sys.argv[3]
  plazi = {r["canonical"]: r for r in read(names)}
  rows = []
  for v in read(review):
    p = plazi[v["canonical"]]
    rows.append({**{c: p.get(c, "") for c in COLS}, "verdict": v["verdict"], "colID": v["colID"], "note": v["note"],
                 "treatment": v["treatment"]})
  rows.sort(key=lambda r: (r["verdict"], r["articleDois"], r["canonical"]))
  # plain TSV like reconcile.py: no quoting or escaping, whitespace (tabs, newlines) collapsed to single spaces
  with open(dst, "w", encoding="utf-8", newline="") as f:
    f.write("\t".join(COLS) + "\n")
    for r in rows:
      f.write("\t".join(" ".join((r[c] or "").split()) for c in COLS) + "\n")


if __name__ == "__main__":
  main()
