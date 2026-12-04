#!/usr/bin/env python3
"""
Summarises the ChecklistBank SQL results (sql/b1-b3, sql/d1) into data/derived/clb_checks.json for the report.

  python3 -I scripts/clb_checks.py --raw data/raw --derived data/derived

b1: is every dataset of the GBIF Plazi installation in CLB, imported, and does COL26.11 XR (317037) have a sector on
    it; the sector list is compared with the one the API gave (data/raw/clb/sectors.tsv.gz).
b2: which verbatim terms carry "sp. nov." in the Plazi feeds.
b3: CLB's own list of Plazi new species of 2025, compared with the TreatmentBank list (plazi_2025_names.tsv).
d1: species of 2025 in each monthly XR; the 317037 row is calibrated against the skill's count (col_2025_names.tsv).
A missing or empty SQL result is reported as pending. Standard library only.
"""
import argparse
import collections
import csv
import gzip
import json
import os

csv.field_size_limit(2 ** 31 - 1)
CALIBRATION_TOLERANCE = 0.01


def tsv(path):
  if not os.path.exists(path):
    return None
  opener = gzip.open if path.endswith(".gz") else open
  with opener(path, "rt", encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def state(r):
  if not r["clb_key"]:
    return "not in CLB"
  if r["clb_deleted"]:
    return "deleted in CLB"
  if not r["last_attempt"]:
    return "never imported"
  return "last import " + r["last_status"].lower()


def b1_summary(rows, sectors):
  out = {"datasets": len(rows), "by_state": dict(collections.Counter(state(r) for r in rows).most_common())}
  out["not_in_clb_by_gbif_year"] = dict(sorted(collections.Counter(
    r["gbif_created"][:4] for r in rows if not r["clb_key"]).items()))
  by_year = collections.defaultdict(collections.Counter)
  for r in rows:
    if r["gbif_created"] >= "2025":
      by_year[r["gbif_created"][:4]]["xr merge sector" if "MERGE" in r["xr_sector_modes"].split(",") else
                                     "no xr merge sector" if r["clb_key"] else "not in CLB"] += 1
  out["created_since_2025"] = {y: dict(c) for y, c in sorted(by_year.items())}
  out["with_xr_sector"] = sum(1 for r in rows if r["xr_sectors"])
  if sectors is not None:
    sql = {r["clb_key"] for r in rows if r["xr_sectors"]}
    clb = {r["clb_key"] for r in rows if r["clb_key"]}
    api = {r["subjectDatasetKey"] for r in sectors} & clb
    out["sector_check"] = {"sql": len(sql), "api": len(api), "sql_only": len(sql - api), "api_only": len(api - sql)}
  return out


def b2_summary(rows):
  marks = collections.Counter()
  for r in rows:
    for term in ("col_name_status", "dwc_nom_status"):
      if r[term]:
        marks[(r["format"], term, r[term], r["combination_year"] == "2025")] += int(r["names"])
  return {"usages_by_marker": [{"format": f, "term": t, "value": v, "year_2025": y, "usages": c}
                               for (f, t, v, y), c in sorted(marks.items(), key=lambda kv: (-kv[1], kv[0]))]}


def b3_summary(rows, plazi):
  if not rows:
    return {"status": "pending" if rows is None else "empty: rerun sql/b3_plazi_spnov_2025.sql"}
  names = {(r["genus"], r["specific_epithet"]) for r in rows}
  tb = {tuple(r["canonical"].split(" ", 1)) for r in plazi}
  return {"usages": len(rows), "datasets": len({r["clb_key"] for r in rows}), "names": len(names),
          "names_in_xr_merged_datasets": len({(r["genus"], r["specific_epithet"]) for r in rows
                                              if r["has_xr_merge_sector"] in ("t", "true")}),
          "in_treatmentbank_list": len(names & tb), "clb_only": len(names - tb), "treatmentbank_only": len(tb - names)}


def d1_summary(rows, skill_count):
  if not rows:
    return {"status": "pending"}
  last = next((r for r in rows if r["release"] == "317037"), None)
  out = {"releases": len(rows), "skill_317037": skill_count}
  if last:
    sql = int(last["species_2025"])
    diff = (sql - skill_count) / skill_count
    out.update(sql_317037=sql, difference=round(diff, 4), calibrated=abs(diff) <= CALIBRATION_TOLERANCE)
  return out


def main():
  ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  ap.add_argument("--raw", required=True)
  ap.add_argument("--derived", required=True)
  args = ap.parse_args()
  clb = os.path.join(args.raw, "clb")
  b1 = tsv(os.path.join(clb, "b1_plazi_in_clb.tsv"))
  b2 = tsv(os.path.join(clb, "b2_plazi_status_survey.tsv"))
  b3 = tsv(os.path.join(clb, "b3_plazi_spnov_2025.tsv"))
  d1 = tsv(os.path.join(clb, "d1_lag_curve.tsv"))
  plazi = tsv(os.path.join(args.derived, "plazi_2025_names.tsv"))
  skill = len(tsv(os.path.join(args.derived, "col_2025_names.tsv")) or [])
  out = {
    "b1": b1_summary(b1, tsv(os.path.join(clb, "sectors.tsv.gz"))) if b1 else {"status": "pending"},
    "b2": b2_summary(b2) if b2 else {"status": "pending"},
    "b3": b3_summary(b3, plazi),
    "d1": d1_summary(d1, skill),
  }
  with open(os.path.join(args.derived, "clb_checks.json"), "w", encoding="utf-8") as f:
    json.dump(out, f, indent=2, sort_keys=True)
    f.write("\n")
  print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
  main()
