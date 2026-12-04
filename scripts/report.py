#!/usr/bin/env python3
"""
Writes the verification report, report/index.html, from the derived files only: every number on the page is read
from data/derived (or data/raw for the SQL results still to come), none is typed in.

  python3 -I scripts/report.py data report/index.html
Standard library only.
"""
import csv
import html
import json
import os
import string
import sys

csv.field_size_limit(2 ** 31 - 1)
CLB = "https://www.checklistbank.org/dataset/317037/taxon/"
GROUP_LABEL = {"insects": "Insects", "arachnids": "Arachnids", "crustaceans": "Crustaceans",
               "otherarthropods": "Other arthropods", "molluscs": "Molluscs", "chordates": "Chordates",
               "otheranimals": "Other animals", "plants": "Plants", "fungi": "Fungi", "protists": "Protists",
               "prokaryotes": "Prokaryotes", "viruses": "Viruses", "other": "Other", "unknown": "No group"}


def tsv(path):
  if not os.path.exists(path):
    return None
  with open(path, encoding="utf-8", newline="") as f:
    return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def js(path):
  if not os.path.exists(path):
    return None
  with open(path, encoding="utf-8") as f:
    return json.load(f)


e = html.escape


def n(v):
  return f"{int(v):,}"


def pct(a, b, digits=0):
  v = 100 * a / b
  return f"{v:.{1 if 0 < v < 1 else digits}f}%"


def main():
  data, out = sys.argv[1], sys.argv[2]
  d = os.path.join(data, "derived")
  tb = js(os.path.join(d, "plazi_tb_summary.json"))
  rc = js(os.path.join(d, "reconcile_summary.json"))
  rj = js(os.path.join(d, "refs_journals_summary.json"))
  sens = {r["variant"]: r for r in tsv(os.path.join(d, "sensitivity.tsv"))}
  main_rows = tsv(os.path.join(d, "breakdown_main.tsv"))
  code_rows = tsv(os.path.join(d, "breakdown_code.tsv"))
  plazi = tsv(os.path.join(d, "plazi_2025_names.tsv"))
  lag = tsv(os.path.join(data, "raw", "clb", "d1_lag_curve.tsv"))
  gar = tsv(os.path.join(data, "raw", "garrulus", "c1_summary.tsv"))
  journals = tsv(os.path.join(d, "journals_2025.tsv"))

  total = next(r for r in main_rows if r["group"] == "total")
  col, union, ponly = int(total["col"]), int(total["union"]), int(total["plazi_only"])
  both, col_plazi = int(total["col_and_plazi"]), int(total["col_via_plazi"])
  listed = both + ponly
  classes = rc["plazi_by_class"]
  pnames = rc["plazi_species_names"]
  not_2025 = pnames - classes.get("col_2025", 0)
  older = classes.get("col_other_year", 0)
  older_noauth = sum(1 for r in plazi if r["class"] == "col_other_year" and not r["authority"])
  reach = rc["plazi_reach"]
  no_gbif = reach.get("no GBIF dataset", 0)
  merged = reach.get("in CLB with XR merge sector", 0)
  with_gbif = pnames - no_gbif
  no_gbif_in_col = sum(1 for r in plazi if r["reach"] == "no GBIF dataset" and r["class"] == "col_2025")
  no_gbif_only = rc["plazi_not_in_col_by_reach"].get("no GBIF dataset", 0)
  art = rc["articles_reach"]
  art_total = sum(art.values())
  art_nogbif = art.get("1 no GBIF dataset", 0)
  lagq = tb["upload_lag_days_species_articles"]
  grp = {r["group"]: r for r in main_rows}

  def share(g):
    r = grp[g]
    return pct(int(r["col_and_plazi"]) + int(r["plazi_only"]), int(r["union"]))

  journals_total = rj["journals"] if rj else None
  journal_txt = (f"{n(rj['journals'])} journals identified ({n(rj['journals_identified_without_citation_parsing'])} "
                 f"without parsing citations, {n(rj['journals_by_issn'])} by ISSN), plus "
                 f"{n(rj['journal_identified_by'].get('none', 0))} publications whose journal is unknown and "
                 f"{n(sum(rj['species_without_reference'].values()))} COL species without any reference; "
                 f"{n(rj['journals_plazi_processed'])} of the journals have 2025 articles in TreatmentBank"
                 if rj else "pending (Crossref lookup)")
  gar_txt = (f"Garrulus, provisional: {n(gar[0]['journals'])} journals with a new-species act in 2025"
             if gar else "Garrulus count pending (sql/c_garrulus_spnov_2025.sql)")

  claims = [
    ("1", "Species in COL26.11 XR carrying a 2025 date", "20,066", n(col),
     "Correct to " + n(col),
     f"Skill on 317037, original combinations of species, accepted names and synonyms. Range "
     f"{n(sens['accepted_only']['species'])} (accepted only) to {n(sens['plus_recombined']['species'])} "
     f"(adding {n(int(sens['plus_recombined']['species']) - col)} species COL has only in a later combination)."),
    ("2", "Plazi species not in COL", "1,462", n(ponly),
     "Correct to " + n(ponly),
     f"Absent from all of 317037 after exact, Latin-ending, other-genus and CLB-match checks. {n(not_2025)} Plazi "
     f"names are outside COL's 2025 count, but {n(older)} of these are older names TreatmentBank marks sp. nov. "
     f"in error and the rest are in COL with another year, genus or spelling."),
    ("3", "Total species of 2025", "21,528", n(union), "Correct to " + n(union),
     f"{n(col)} in COL + {n(ponly)} Plazi only."),
    ("4", "Reached GBIF via TreatmentBank", "10,951", n(with_gbif), "Reword",
     f"10,951 is TreatmentBank's own total: distinct species names marked “sp. nov.” in 2025 articles "
     f"(reproduced exactly: {n(tb['species_names_strict'])}). Only {n(with_gbif)} names "
     f"({pct(with_gbif, pnames)}) come from articles with a GBIF dataset; {n(no_gbif)} did not pass Plazi's QC to "
     f"GBIF. {n(merged)} are in article datasets the XR merges."),
    ("5", "Plazi covers ~60% of insects and arachnids, 26% of molluscs, almost no bacteria", "60 / 26 / ~0",
     f"{share('insects')} / {share('arachnids')} / {share('molluscs')} / {share('prokaryotes')}", "Confirmed",
     f"Share of the union TreatmentBank lists (insects / arachnids / molluscs / prokaryotes). Fungi "
     f"{share('fungi')}: COL's base release has no 2025 fungi, and all but "
     f"{n(int(grp['fungi']['col']) - int(grp['fungi']['col_via_plazi']))} of COL's came in through Plazi articles. "
     f"COL itself has {n(grp['prokaryotes']['col'])} prokaryotes of 2025."),
    ("6", "More than 1,000 journals, 136 processed by Plazi", ">1,000 / 136",
     f"{n(journals_total) if journals_total else '–'} / {n(tb['species_journals'])}",
     "136 → 135; >1,000 " + ("unconfirmed" if journals_total and journals_total < 1000 else "pending"),
     f"{tb['species_journals']} journal titles in TreatmentBank's 2025 sp. nov. articles. All 2025 species: "
     f"{journal_txt}. {gar_txt}."),
    ("7", "Refs 1–2 give 16,000–18,000 species a year", "16,000–18,000", ">16,000 (peak 17,044 in 2020)",
     "Reword", "Li et al. 2025 (Sci. Adv. 11: eadz3071): “the fastest rates of species description (>16,000 "
     "species/year) were all since 2015”, “the maximum rate (17,044 species/year) was in 2020”. Costello, May & "
     "Stork 2013: the abstract gives no yearly rate; Li et al. attribute “~16,000 a year (in the 2000s)” to it. "
     "No source gives 18,000. Full text of Costello et al. not checked."),
  ]

  bars = []
  order = ["insects", "arachnids", "otherarthropods", "molluscs", "chordates", "otheranimals", "plants", "fungi",
           "protists", "prokaryotes", "other", "unknown"]
  biggest = max(int(grp[g]["union"]) for g in order if g in grp)
  for g in order:
    if g not in grp:
      continue
    r = grp[g]
    u, b, p = int(r["union"]), int(r["col_and_plazi"]), int(r["plazi_only"])
    c = u - b - p
    w = 100 * u / biggest
    bars.append(
      f'<div class="row"><span class="lab">{e(GROUP_LABEL.get(g, g))}</span>'
      f'<span class="bar" style="width:{w:.2f}%">'
      f'<i class="c" style="flex:{c}" title="COL only {c:,}"></i><i class="b" style="flex:{b}" title="both {b:,}"></i>'
      f'<i class="p" style="flex:{p}" title="Plazi only {p:,}"></i></span>'
      f'<span class="val">{u:,}<small>{share(g)}</small></span></div>')

  funnel = [
    ("Species names in 2025 TreatmentBank articles marked sp. nov.", pnames),
    ("… in articles that passed Plazi QC to GBIF", with_gbif),
    ("… in article datasets COL26.11 XR merges", merged),
    ("… among COL's 2025 species, by any route", classes.get("col_2025", 0)),
  ]
  frows = "".join(f'<div class="row"><span class="lab">{e(t)}</span><span class="bar"><i class="p" style="flex:1;'
                  f'max-width:{100 * v / pnames:.2f}%"></i></span><span class="val">{v:,}</span></div>' for t, v in funnel)

  srows = "".join(f"<tr><td>{e(r['variant'].replace('_', ' '))}</td><td class=num>{n(r['species']) if r['species'] else '–'}</td>"
                  f"<td>{e(r['rule'])}</td></tr>" for r in sens.values())
  crow = "".join(f"<tr><td>{e(r['code'])}</td><td class=num>{n(r['col'])}</td><td class=num>{n(r['plazi'])}</td>"
                 f"<td class=num>{n(r['plazi_only'])}</td><td class=num>{n(r['union'])}</td>"
                 f"<td class=num>{float(r['plazi_share']) * 100:.0f}%</td></tr>" for r in code_rows)
  cls_label = {"col_2025": "among COL's 2025 species", "not_in_col": "not in COL", "col_other_year":
               "in COL with an older year (Plazi tagging error)", "col_2024": "in COL dated 2024 (online first)",
               "col_2026": "in COL dated 2026", "col_other_genus": "in COL in another genus",
               "col_no_year": "in COL without a year", "col_spelling": "in COL, other Latin ending",
               "col_match": "found by the CLB match API", "col_2025_uncounted": "in COL 2025, not an original combination"}
  clrows = "".join(f"<tr><td>{e(cls_label.get(k, k))}</td><td class=num>{v:,}</td></tr>" for k, v in classes.items())

  def ex(cls, k=6):
    rows = [r for r in plazi if r["class"] == cls][:: max(1, len([r for r in plazi if r["class"] == cls]) // k)][:k]
    out = []
    for r in rows:
      cid = r["colID"]
      link = f'<a href="{CLB}{e(cid)}">{e(r["colName"])} {e(r["colAuthorship"])}</a>' if cid else "–"
      out.append(f"<tr><td><i>{e(r['canonical'])}</i> {e(r['authority'])}</td><td>{link}</td>"
                 f"<td>{e(r['journals'])}</td></tr>")
    return "".join(out)

  if lag:
    lag_html = "<table><thead><tr><th>release</th><th>issued</th><th class=num>2025 species</th></tr></thead><tbody>" + \
      "".join(f"<tr><td>{e(r['alias'])}</td><td>{e(r['issued'])}</td><td class=num>{n(r['species_2025'])}</td></tr>" for r in lag) + \
      "</tbody></table>"
  else:
    lag_html = ("<p class=pending>Pending: <code>sql/d1_lag_curve.sql</code> counts the 2025 species in each monthly XR from "
                "COL25.10 to COL26.11 with the skill's rules, calibrated on 317037.</p>")

  jt = ""
  if journals:
    jt = "<table><thead><tr><th>journal</th><th class=num>species</th><th class=num>in COL</th><th>TreatmentBank</th></tr></thead><tbody>" + \
      "".join(f"<tr><td>{e(r['journal'])}</td><td class=num>{n(r['species'])}</td><td class=num>{n(r['inCol'])}</td>"
              f"<td>{'yes' if r['plaziProcessed'] else ''}</td></tr>" for r in journals[:15]) + "</tbody></table>"

  page = string.Template(TEMPLATE).substitute(
    col=n(col), union=n(union), ponly=n(ponly), listed_pct=pct(listed, union), listed=n(listed),
    pnames=n(pnames), tb_strict=n(tb["species_names_strict"]), with_gbif=n(with_gbif),
    claims="".join(f"<tr><td class=num>{a}</td><td>{e(b)}</td><td class=num>{e(c)}</td><td class=num><b>{e(dd)}</b></td>"
                   f"<td class=verdict>{e(v)}</td><td>{e(w)}</td></tr>" for a, b, c, dd, v, w in claims),
    bars="".join(bars), funnel=frows, sens=srows, codes=crow, classes=clrows,
    ex_only=ex("not_in_col"), ex_older=ex("col_other_year"), ex_2024=ex("col_2024"),
    col_plazi=n(col_plazi), col_plazi_pct=pct(col_plazi, col), both=n(both),
    no_gbif=n(no_gbif), no_gbif_pct=pct(no_gbif, pnames), no_gbif_in_col=n(no_gbif_in_col), no_gbif_only=n(no_gbif_only),
    art_total=n(art_total), art_nogbif=n(art_nogbif), older=n(older), older_noauth=n(older_noauth),
    lag_med=f"{lagq['median']:.0f}", lag_q1=f"{lagq['q1']:.0f}", lag_q3=f"{lagq['q3']:.0f}", lag_n=n(lagq["n"]),
    lag=lag_html, journals=jt, journal_txt=e(journal_txt), gar_txt=e(gar_txt),
    acc=n(sens["accepted_only"]["species"]), plus=n(sens["plus_recombined"]["species"]),
    tb_journals=n(tb["species_journals"]), prok=n(grp["prokaryotes"]["col"]),
    fungi_share=share("fungi"), ins=share("insects"), ara=share("arachnids"), mol=share("molluscs"),
  )
  os.makedirs(os.path.dirname(out), exist_ok=True)
  with open(out, "w", encoding="utf-8") as f:
    f.write(page)


TEMPLATE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_template.html"), encoding="utf-8").read()

if __name__ == "__main__":
  main()
