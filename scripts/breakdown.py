#!/usr/bin/env python3
"""
Breaks the 2025 figures down by taxGroup and by nomenclatural code.

  python3 -I scripts/breakdown.py --union data/derived/union_2025_names.tsv \
      --plazi data/derived/plazi_2025_names.tsv --vocab data/raw/clb/vocab_taxgroup.json --out data/derived [--year 2025]

Writes breakdown_taxgroup.tsv (every group of the CLB TaxGroup vocabulary in hierarchy order, each including its
subgroups, then 'unknown'), breakdown_code.tsv, and breakdown_taxgroup_code.tsv (top level groups x code).
Columns (for another --year, its number replaces 2025):
  col                 2025 species in COL26.11 XR (the skill's count)
  col_via_plazi       ... whose source dataset is in the Plazi installation (article datasets merged by the XR)
  col_via_base        ... from a curated checklist of the base release
  col_via_xr_other    ... from another source the XR merges (ZooBank, ...)
  col_and_plazi       ... that TreatmentBank lists too
  plazi               Plazi (TreatmentBank) new species names of 2025, all classes
  plazi_in_col_2025   ... among COL's 2025 species
  plazi_only          ... not in COL at all
  col_misdated        ... in COL, but with an older year a COL source got wrong (reviewed, see reconcile.py)
  col_undated         ... in COL without the year or authorship that would date it (reviewed)
  union               col + plazi_only + col_misdated + col_undated, the headline total
  plazi_share         share of the union that TreatmentBank lists: (COL names Plazi also has + plazi_only +
                      col_misdated + col_undated) / union
  journals            distinct journals of the union's names (ISSN, else normalised title)
Standard library only.
"""
import argparse
import csv
import json
import os
import re
from collections import Counter, defaultdict

csv.field_size_limit(2 ** 31 - 1)
# taxGroup names of the export that the vocabulary (fetched later from the API) spells differently
ALIASES = {"crustacean": "crustaceans"}
MAIN = ["insects", "arachnids", "crustaceans", "otherarthropods", "molluscs", "chordates", "otheranimals",
        "plants", "fungi", "protists", "prokaryotes", "viruses"]


def read_tsv(path):
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def journal_key(issn, title):
  issn = (issn or "").split(";")[0].strip().upper()
  if issn:
    return "issn:" + issn
  t = re.sub(r"[^a-z0-9 ]", " ", (title or "").split(";")[0].lower())
  t = " ".join(w for w in t.split() if w not in ("the", "of", "and", "journal"))
  return "title:" + t if t else ""


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--union", required=True)
  ap.add_argument("--plazi", required=True)
  ap.add_argument("--vocab", required=True)
  ap.add_argument("--out", required=True)
  ap.add_argument("--year", type=int, default=2025)
  args = ap.parse_args()
  in_col = f"plazi_in_col_{args.year}"
  vocab = {g["name"]: g for g in json.load(open(args.vocab, encoding="utf-8"))}
  order = list(vocab) + ["unknown"]

  def groups(g):
    """The group and its primary ancestors: a group column counts its subgroups."""
    g = ALIASES.get(g, g)
    if not g or g not in vocab:
      return ["unknown"]
    out = [g]
    p = vocab[g].get("primaryParent")
    while p and p not in out:
      out.append(p)
      p = vocab.get(p, {}).get("primaryParent")
    return out

  def top(g):
    gs = groups(g)
    for m in MAIN:
      if m in gs:
        return m
    return "other" if gs != ["unknown"] else "unknown"

  union = read_tsv(args.union)
  plazi = read_tsv(args.plazi)
  stray = {ALIASES.get(r["taxGroup"], r["taxGroup"]) for r in union + plazi} - set(vocab) - {""}
  if stray:
    raise SystemExit(f"taxGroups missing from the vocabulary, add them to ALIASES: {sorted(stray)}")
  cols = ["col", "col_via_plazi", "col_via_base", "col_via_xr_other", "col_and_plazi", "plazi", in_col, "plazi_only",
          "col_misdated", "col_undated", "union", "plazi_share", "journals"]

  def tally(key_fn, keys):
    t = defaultdict(Counter)
    jour = defaultdict(set)
    for r in union:
      for k in key_fn(r["taxGroup"], r["code"]):
        c = t[k]
        c["union"] += 1
        if r["origin"] == "COL":
          c["col"] += 1
          c["col_via_" + r["path"]] += 1
        elif r["origin"] == "COL misdated":
          c["col_misdated"] += 1
        elif r["origin"] == "COL undated":
          c["col_undated"] += 1
        if r["inPlazi"] == "yes":
          c["plazi_listed"] += 1
          if r["origin"] == "COL":
            c["col_and_plazi"] += 1
        j = journal_key(r["issn"], r["journal"])
        if j:
          jour[k].add(j)
    for r in plazi:
      for k in key_fn(r["taxGroup"], r["code"]):
        t[k]["plazi"] += 1
        if r["class"] == f"col_{args.year}":
          t[k][in_col] += 1
        if r["class"] == "not_in_col":
          t[k]["plazi_only"] += 1
    rows = []
    for k in keys:
      c = t.get(k)
      if not c:
        continue
      row = {"group": k, **{x: c[x] for x in cols if x not in ("plazi_share", "journals")}}
      row["plazi_share"] = f"{c['plazi_listed'] / c['union']:.3f}" if c["union"] else ""
      row["journals"] = len(jour[k])
      rows.append(row)
    return rows

  def write(path, first, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
      f.write("\t".join([first] + cols) + "\n")
      for r in rows:
        f.write("\t".join([r["group"]] + [str(r[c]) for c in cols]) + "\n")

  codes = sorted({r["code"] or "unknown" for r in union} | {r["code"] or "unknown" for r in plazi})
  total = lambda g, c: ["total"]
  write(os.path.join(args.out, "breakdown_taxgroup.tsv"), "taxGroup",
        tally(total, ["total"]) + tally(lambda g, c: groups(g), order))
  write(os.path.join(args.out, "breakdown_code.tsv"), "code",
        tally(total, ["total"]) + tally(lambda g, c: [c or "unknown"], codes))
  write(os.path.join(args.out, "breakdown_main.tsv"), "group",
        tally(total, ["total"]) + tally(lambda g, c: [top(g)], MAIN + ["other", "unknown"]))
  # top level group x code, union counts
  cross = Counter((top(r["taxGroup"]), r["code"] or "unknown") for r in union)
  with open(os.path.join(args.out, "breakdown_taxgroup_code.tsv"), "w", encoding="utf-8") as f:
    f.write("group\t" + "\t".join(codes) + "\n")
    for g in MAIN + ["other", "unknown"]:
      if any(cross[(g, c)] for c in codes):
        f.write(g + "\t" + "\t".join(str(cross[(g, c)]) for c in codes) + "\n")


if __name__ == "__main__":
  main()
