#!/usr/bin/env python3
"""
Compares Garrulus' provisional list of 2025 new species (sql/c_garrulus_spnov_2025.sql) with COL and Plazi, and
uses Garrulus' journals for a firm lower bound on the number of journals that published a 2025 species.

  python3 -I scripts/garrulus_compare.py --raw data/raw --derived data/derived --lists data/lists \
      --coldp-zip clb-exports/....zip

Names: each Garrulus name is placed by its XR match (usage_id, a COL26.11 XR id) or, without one, by name: in COL's
2025 count, elsewhere in the XR (the export says with which year), or not in the XR.
Journals: two ISSNs are one journal when a Crossref record lists both. The lower bound counts the distinct journals
with an ISSN among ours (data/lists/journals_2025.tsv) and Garrulus' (c3_journals.tsv); journals known by title only are left
out, so it cannot double count a journal under two spellings.
Writes data/derived/garrulus_summary.json. Missing Garrulus files make it write {"status": "pending"}. Standard library.
"""
import argparse
import collections
import csv
import gzip
import io
import json
import os
import re
import zipfile

csv.field_size_limit(2 ** 31 - 1)
YEAR = re.compile(r"\b(1[5-9]\d\d|20\d\d)\b")


def tsv(path):
  if not os.path.exists(path):
    return None
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


class Issns:
  """Union-find over ISSNs that Crossref lists for the same journal."""

  def __init__(self):
    self.parent = {}

  def find(self, x):
    self.parent.setdefault(x, x)
    while self.parent[x] != x:
      self.parent[x] = self.parent[self.parent[x]]
      x = self.parent[x]
    return x

  def join(self, items):
    items = [i.upper() for i in items if i]
    for a in items[1:]:
      ra, rb = self.find(items[0]), self.find(a)
      if ra != rb:
        self.parent[max(ra, rb)] = min(ra, rb)


def xr_years(zip_path, ids):
  """Authorship year and bracketing of the given usage ids in the export."""
  out = {}
  with zipfile.ZipFile(zip_path) as z:
    member = next(n for n in z.namelist() if n.endswith("NameUsage.tsv"))
    with io.TextIOWrapper(z.open(member), encoding="utf-8") as f:
      head = f.readline().rstrip("\n").split("\t")
      ix = {h.split(":")[-1]: i for i, h in enumerate(head)}
      for line in f:
        p = line.rstrip("\n").split("\t")
        if p[ix["ID"]] in ids:
          auth = p[ix["authorship"]]
          years = YEAR.findall(p[ix["combinationAuthorshipYear"]] or auth)
          out[p[ix["ID"]]] = (int(years[-1]) if years else None, auth.startswith("("))
  return out


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--raw", required=True)
  ap.add_argument("--derived", required=True)
  ap.add_argument("--lists", required=True, help="output folder of scripts/lists.py")
  ap.add_argument("--coldp-zip", required=True)
  args = ap.parse_args()
  gd = os.path.join(args.raw, "garrulus")
  out_path = os.path.join(args.derived, "garrulus_summary.json")
  c0, c1, c2, c3 = (tsv(os.path.join(gd, f)) for f in
                    ("c0_state.tsv", "c1_summary.tsv", "c2_names.tsv", "c3_journals.tsv"))
  if not (c0 and c1 and c2 and c3):
    with open(out_path, "w", encoding="utf-8") as f:
      f.write('{"status": "pending"}\n')
    return
  col = {r["ID"] for r in tsv(os.path.join(args.derived, "col_2025_names.tsv"))}
  union = {r["name"] for r in tsv(os.path.join(args.derived, "union_2025_names.tsv"))}
  plazi = {r["canonical"] for r in tsv(os.path.join(args.derived, "plazi_2025_names.tsv"))}

  names = {}
  for r in c2:
    names.setdefault(r["name"], r)
  elsewhere = {r["usage_id"] for r in names.values() if r["usage_id"] and r["usage_id"] not in col}
  years = xr_years(args.coldp_zip, elsewhere)
  classes = collections.Counter()
  for name, r in names.items():
    uid = r["usage_id"]
    if uid in col or name in union:
      classes["in the 2025 union"] += 1
    elif uid:
      y, bracketed = years.get(uid, (None, False))
      classes["in the XR, recombination" if bracketed else "in the XR, no year" if y is None else
              "in the XR, 2024" if y == 2024 else "in the XR, 2025 but not counted" if y == 2025 else
              "in the XR, 2026" if y == 2026 else "in the XR, older name"] += 1
    else:
      classes["not in the XR, abbreviated genus" if re.match(r"^[A-Z]\. ", name) else "not in the XR"] += 1

  issns = Issns()
  with gzip.open(os.path.join(args.raw, "crossref", "works.jsonl.gz"), "rt", encoding="utf-8") as f:
    for line in f:
      w = json.loads(line)
      if w.get("found"):
        issns.join(list(w.get("issn") or []) + [t.get("value") for t in w.get("issnTypes") or []])
  ours_rows = [r["issn"].upper().split(";") for r in tsv(os.path.join(args.lists, "journals_2025.tsv"))
               if r["type"] != "monograph" and r["issn"]]
  for row in ours_rows:
    issns.join(row)
  ours = {issns.find(row[0]) for row in ours_rows}
  theirs = {issns.find(r["issn_l"].upper()) for r in c3 if r["issn_l"]}
  state = c0[0]
  summary = {
    "queried": state["queried"][:10],
    "current_xr": re.search(r"\d+", state["current_xr"]).group(),
    "works": int(state["works"]), "works_2025": int(state["works_2025"]),
    "works_2025_with_acts": int(state["works_2025_with_acts"]),
    "spnov_names": int(c1[0]["names"]), "spnov_works": int(c1[0]["works"]), "spnov_journals": int(c1[0]["journals"]),
    "names_by_class": dict(classes.most_common()),
    "names_on_plazi_list": len(set(names) & plazi),
    "journals_with_issn_ours": len(ours), "journals_with_issn_garrulus": len(theirs),
    "journals_with_issn_garrulus_only": len(theirs - ours), "journals_with_issn_lower_bound": len(ours | theirs),
  }
  with open(out_path, "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, sort_keys=True)
    f.write("\n")
  print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
  main()
