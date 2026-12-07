#!/usr/bin/env python3
"""
Lists the TreatmentBank names of 2025 marked "sp. nov." that COL26.11 XR knows as older species (reconcile class
col_other_year), with a link to the treatment, for Plazi to check.

  python3 -I scripts/older_names.py data/derived/plazi_2025_names.tsv data/derived/plazi_older_names.tsv
Standard library only.
"""
import csv
import sys

csv.field_size_limit(2 ** 31 - 1)
COLS = ["canonical", "authority", "colID", "colName", "colAuthorship", "colYear", "colStatus", "journals",
        "articleDois", "treatment"]


def main():
  src, dst = sys.argv[1], sys.argv[2]
  with open(src, encoding="utf-8", newline="") as f:
    rows = [r for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE) if r["class"] == "col_other_year"]
  rows.sort(key=lambda r: (r["articleDois"], r["canonical"]))
  with open(dst, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar="\\", lineterminator="\n")
    w.writerow(COLS)
    for r in rows:
      r["treatment"] = "https://treatment.plazi.org/id/" + r["firstTreatment"] if r["firstTreatment"] else ""
      w.writerow([r[c] for c in COLS])


if __name__ == "__main__":
  main()
