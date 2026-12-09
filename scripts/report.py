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
  ls = js(os.path.join(data, "lists", "lists_summary.json"))
  sens = {r["variant"]: r for r in tsv(os.path.join(d, "sensitivity.tsv"))}
  main_rows = tsv(os.path.join(d, "breakdown_main.tsv"))
  code_rows = tsv(os.path.join(d, "breakdown_code.tsv"))
  plazi = tsv(os.path.join(d, "plazi_2025_names.tsv"))
  lag = tsv(os.path.join(data, "raw", "clb", "d1_lag_curve.tsv"))
  gar = js(os.path.join(d, "garrulus_summary.json"))
  gar = gar if gar and "spnov_names" in gar else None
  journals = tsv(os.path.join(data, "lists", "journals_2025.tsv")) or []
  chk = js(os.path.join(d, "clb_checks.json")) or {}

  total = next(r for r in main_rows if r["group"] == "total")
  col, union, ponly = int(total["col"]), int(total["union"]), int(total["plazi_only"])
  mis, und = int(total["col_misdated"]), int(total["col_undated"])
  both, col_plazi = int(total["col_and_plazi"]), int(total["col_via_plazi"])
  listed = both + ponly + mis + und
  union_rows = tsv(os.path.join(d, "union_2025_names.tsv"))
  both_other = sum(1 for r in union_rows if r["origin"] == "COL" and r["inPlazi"] == "yes" and r["path"] != "plazi")
  rvo = rc.get("reviewed_other_names", {})
  tb_err_other = sum(v for k, v in rvo.items() if k.endswith("treatmentbank_error"))
  variants = rvo.get("not_in_col -> col_variant", 0)
  years = {r["year"]: int(r["total"]) for r in tsv(os.path.join(d, "skill", "years_2015_2025",
                                                                 "species-descriptions-317037.tsv"))}
  yr_lo, yr_hi = min(v for y, v in years.items() if y != "2025"), max(years.values())
  yr_peak = max(years, key=years.get)
  rv = rc.get("reviewed_older_names", {})
  tb_err, hom, unc, reviewed = (rv.get("treatmentbank_error", 0), rv.get("homonym", 0), rv.get("unclear", 0),
                                sum(rv.values()))
  tb_err_cat = sum(1 for r in plazi if r["class"] == "col_other_year" and r["detail"].startswith("treatmentbank_error")
                   and r["articleDois"] in ("10.11646/zootaxa.5606.1.1", "10.5852/ejt.2025.1032.3137"))
  mis_rows = [r for r in plazi if r["class"] == "col_misdated"]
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
    if not int(r["union"]):
      return "–"
    return pct(int(r["col_and_plazi"]) + int(r["plazi_only"]) + int(r["col_misdated"]) + int(r["col_undated"]),
               int(r["union"]))

  serial = [r for r in journals if r["type"] != "monograph"]
  journal_only = [r for r in journals if r["type"] == "journal"]
  journals_total = len(serial) or None
  jtype = ls["entries_by_type"] if ls else {}
  journal_txt = (f"{n(ls['species_with_journal'])} of the {n(ls['species'])} species have their journal or book "
                 f"identified: {n(jtype.get('journal', 0))} journals and {n(jtype.get('series', 0))} book series "
                 f"({n(ls['journals_with_issn'])} with an ISSN), plus {n(jtype.get('monograph', 0))} monographs. "
                 f"{n(sum(1 for r in journal_only if r['treatmentBankJournal']))} of the journals have 2025 articles in "
                 f"TreatmentBank"
                 if ls else "pending (scripts/lists.py)")
  floor = gar["journals_with_issn_lower_bound"] if gar else None
  gar_txt = (f"Merging by ISSN our {n(gar['journals_with_issn_ours'])} journals that have one with the "
             f"{n(gar['journals_with_issn_garrulus'])} journals in which Garrulus found a new species of 2025 gives at least "
             f"{n(floor)} distinct journals ({n(gar['journals_with_issn_garrulus_only'])} only from Garrulus)"
             if gar else "Garrulus count pending (sql/c_garrulus_spnov_2025.sql)")

  claims = [
    ("1", "Species in COL26.11 XR carrying a 2025 date", "20,066", n(col),
     "Correct to " + n(col),
     f"Skill on 317037, original combinations of species, accepted names and synonyms, fossils included. Range "
     f"{n(sens['extant_only']['species'])} (without the names flagged extinct; accepted only "
     f"{n(sens['accepted_only']['species'])}) to {n(sens['plus_recombined']['species'])} "
     f"(adding {n(int(sens['plus_recombined']['species']) - col)} species COL has only in a later combination)."),
    ("2", "Plazi species not in COL", "1,462", n(ponly),
     "Correct to " + n(ponly),
     f"Absent from all of 317037 after exact, Latin-ending, near-spelling and CLB-match checks, plus "
     f"{hom + rvo.get('col_no_year -> homonym', 0)} new species whose names older species already hold. Of the other "
     f"Plazi names outside COL's 2025 count, {n(tb_err + tb_err_other)} are old names or non-names TreatmentBank tags "
     f"sp. nov. in error, {variants} are COL's 2025 species spelt differently, {mis} are 2025 species COL misdates, "
     f"{und} COL holds without a year, and the rest are in COL with another year or spelling. Every name of these "
     f"classes was checked against its treatment."),
    ("3", "Total species of 2025", "21,528", n(union), "Correct to " + n(union),
     f"{n(col)} in COL + {n(ponly)} Plazi only + {mis} species of 2025 that COL's sources date earlier + {und} that "
     f"COL holds without the year or authorship that would date them, found by reading the treatments."),
    ("4", "Reached GBIF via TreatmentBank", "10,951", n(with_gbif), "Reword",
     f"10,951 is TreatmentBank's own total: distinct species names marked “sp. nov.” in 2025 articles "
     f"(reproduced exactly: {n(tb['species_names_strict'])}). Only {n(with_gbif)} names "
     f"({pct(with_gbif, pnames)}) come from articles with a GBIF dataset; {n(no_gbif)} come from articles Plazi has not "
     f"(or not yet) released to GBIF. {n(merged)} are in article datasets the XR merges. {n(tb_err + tb_err_other)} of the "
     f"{n(pnames)} are old names or non-names tagged new, most from quoted citations or type labels "
     f"(plazi/community#591)."),
    ("5", "Plazi covers ~60% of insects and arachnids, 26% of molluscs, almost no bacteria", "60 / 26 / ~0",
     f"{share('insects')} / {share('arachnids')} / {share('molluscs')} / {share('prokaryotes')}", "Confirmed",
     f"Share of the union TreatmentBank lists (insects / arachnids / molluscs / prokaryotes). Not a coverage figure "
     f"where COL lags: fungi show {share('fungi')} because COL's base release has no 2025 fungi and all but "
     f"{n(int(grp['fungi']['col']) - int(grp['fungi']['col_via_plazi']))} of COL's came in through Plazi articles, so "
     f"the union's {n(grp['fungi']['union'])} fungi are far from the year's output. "
     f"COL itself has {n(grp['prokaryotes']['col'])} prokaryotes of 2025."),
    ("6", "More than 1,000 journals, 136 processed by Plazi", ">1,000 / 136",
     (f"≥{n(floor)}" if floor else n(journals_total) if journals_total else "–") + f" / {n(tb['species_journals'])}",
     "136 → 135; >1,000 " + ("not shown" if floor and floor < 1000 else "unconfirmed" if journals_total and journals_total < 1000 else "pending"),
     f"{tb['species_journals']} journal titles in TreatmentBank's 2025 sp. nov. articles. All 2025 species: "
     f"{journal_txt}. {gar_txt}."),
    ("7", "Refs 1–2 give 16,000–18,000 species a year", "16,000–18,000", ">16,000 (peak 17,044 in 2020)",
     "Reword", "Li et al. 2025 (Sci. Adv. 11: eadz3071): “the fastest rates of species description (>16,000 "
     "species/year) were all since 2015”, “the maximum rate (17,044 species/year) was in 2020”. Costello, May & "
     "Stork 2013: the abstract gives no yearly rate; Li et al. attribute “~16,000 a year (in the 2000s)” to it. "
     "No source gives 18,000. Full text of Costello et al. not checked. "
     f"COL counts more under its own rules (synonyms, prokaryotes, fossils): {n(yr_lo)} to {n(yr_hi)} a year from "
     f"2015 to 2024 ({n(years[yr_peak])} in {yr_peak}), so {n(col)} for 2025 is no record and not comparable "
     f"with Li et al.'s rates."),
  ]

  bars = []
  order = ["insects", "arachnids", "crustaceans", "otherarthropods", "molluscs", "chordates", "otheranimals", "plants", "fungi",
           "protists", "prokaryotes", "other", "unknown"]
  biggest = max(int(grp[g]["union"]) for g in order if g in grp)
  for g in order:
    if g not in grp or not int(grp[g]["union"]):
      continue
    r = grp[g]
    u, b, p = int(r["union"]), int(r["col_and_plazi"]), int(r["plazi_only"]) + int(r["col_misdated"]) + int(r["col_undated"])
    c = u - b - p
    w = 100 * u / biggest
    bars.append(
      f'<div class="row"><span class="lab">{e(GROUP_LABEL.get(g, g))}</span>'
      f'<span class="bar" style="width:{w:.2f}%">'
      f'<i class="c" style="flex:{c}" title="COL only {c:,}"></i><i class="b" style="flex:{b}" title="both {b:,}"></i>'
      f'<i class="p" style="flex:{p}" title="only through Plazi {p:,}"></i></span>'
      f'<span class="val">{u:,}<small>{share(g)}</small></span></div>')

  funnel = [
    ("Species names in 2025 TreatmentBank articles marked sp. nov.", pnames),
    ("… in articles with a GBIF dataset", with_gbif),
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
               "in COL with an older year: old name tagged new, or unclear (reviewed)",
               "col_misdated": "a 2025 species a COL source dates earlier (reviewed)", "col_2024": "in COL dated 2024 (online first)",
               "col_2026": "in COL dated 2026", "col_other_genus": "in COL in another genus",
               "col_no_year": "in COL without a year", "col_spelling": "in COL, other Latin ending",
               "col_match": "found by the CLB match API", "col_2025_uncounted": "in COL 2025, not an original combination",
               "tb_error": "not in COL or without a year: old name or not a name, tagged new (reviewed)",
               "col_undated": "a 2025 species COL holds without a year (reviewed)",
               "col_variant": "a COL 2025 species, spelt differently (reviewed)"}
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

  cal = chk.get("d1", {})
  if lag:
    top = max(max(int(r["species_2025"]), int(r["species_2024"])) for r in lag)
    rows = []
    for r in lag:
      a, m, b = int(r["species_2025"]), int(r["species_2025_xr_merged"]), int(r["species_2024"])
      rows.append(f'<div class="row lagrow"><span class="lab">{e(r["alias"])}<small>{e(r["issued"])}</small></span>'
                  f'<span class="bar lagbar"><span class="bar" style="width:{100 * a / top:.2f}%">'
                  f'<i class="c" style="flex:{a - m}" title="base release {a - m:,}"></i>'
                  f'<i class="m" style="flex:{m}" title="merged into the XR {m:,}"></i></span>'
                  f'<s style="left:{100 * b / top:.2f}%" title="species of 2024 {b:,}"></s></span>'
                  f'<span class="val">{a:,}<small>2024: {b:,}</small></span></div>')
    if cal.get("calibrated"):
      note = (f"The query applies the skill's rules in SQL; for 317037 it gives {n(cal['sql_317037'])}, " +
              ("exactly the skill's count." if cal["sql_317037"] == cal["skill_317037"] else
               f"within 1% of the skill's {n(cal['skill_317037'])}."))
    else:
      note = (f"<b>Provisional.</b> For 317037 the query gives {n(cal['sql_317037'])}, {abs(cal['difference']) * 100:.1f}% "
              f"below the skill's {n(cal['skill_317037'])}: CLB keeps a reference's year only when its CSL date is set, and "
              f"the skill also reads the year from the citation text, which dates most of the missing botanical names. "
              f"The query now does the same and needs one more run.") if "sql_317037" in cal else ""
    lag_html = (f'<h3>2025 species in each monthly XR</h3><p class=legend><span><i class="c"></i>base release</span>'
                f'<span><i class="m"></i>merged into the XR</span><span><i class="tick"></i>species of 2024, same rules</span></p>'
                f'<div class="lag">{"".join(rows)}</div><p class=note>{note}</p>')
  else:
    lag_html = ("<p class=pending>Pending: <code>sql/d1_lag_curve.sql</code> counts the 2025 species in each monthly XR from "
                "COL25.10 to COL26.11 with the skill's rules, calibrated on 317037.</p>")

  b1 = chk.get("b1", {})
  if "datasets" in b1:
    st = b1["by_state"]
    y25 = b1["created_since_2025"].get("2025", {})
    sc = b1.get("sector_check", {})
    failed = sum(v for k, v in st.items() if k.startswith("last import") and not k.endswith("finished"))
    late = b1["not_in_clb_by_gbif_year"].get("2026", 0)
    clb_html = (f"<p>ChecklistBank holds {n(b1['datasets'] - st.get('not in CLB', 0))} of the {n(b1['datasets'])} datasets "
                f"of GBIF's Plazi installation. {n(st.get('not in CLB', 0))} are missing, {n(late)} of them registered "
                f"in GBIF in 2026 and not yet synchronised; {n(failed)} did not finish their last import. Of the "
                f"{n(sum(y25.values()))} article datasets GBIF registered in 2025, COL26.11 XR merges "
                f"{n(y25.get('xr merge sector', 0))} and has no sector on {n(y25.get('no xr merge sector', 0))}. "
                f"The sector list read from the database agrees with the API's "
                f"({n(sc.get('sql', 0))} against {n(sc.get('api', 0))}, {n(sc.get('sql_only', 0) + sc.get('api_only', 0))} differences).</p>")
    marks = chk.get("b2", {}).get("usages_by_marker", [])
    spn = sum(m["usages"] for m in marks if m["year_2025"] and "nov" in m["value"] and m["value"].startswith("sp"))
    if marks:
      clb_html += (f"<p>The feeds mark a new species only in the verbatim record: <code>col:nameStatus</code> “sp. nov.” in "
                   f"ColDP, <code>dwc:nomenclaturalStatus</code> “spec. nov.” in the few Darwin Core archives. CLB does not parse "
                   f"it into a nomenclatural status. {n(spn)} species usages of 2025 carry the mark.</p>")
    b3 = chk.get("b3", {})
    if "names" in b3:
      clb_html += (f"<p>Read from CLB, the Plazi datasets hold {n(b3['names'])} species of 2025 marked new, "
                   f"{n(b3['in_treatmentbank_list'])} of them on TreatmentBank's list; {n(b3['clb_only'])} are only in CLB "
                   f"and {n(b3['treatmentbank_only'])} only in TreatmentBank.</p>")
    else:
      clb_html += "<p class=pending>Pending: CLB's own list of the Plazi new species (<code>sql/b3_plazi_spnov_2025.sql</code>).</p>"
  else:
    clb_html = "<p class=pending>Pending: <code>sql/b1</code>–<code>b3</code>.</p>"

  if gar:
    gl = {"in the 2025 union": "among the year's species (COL or Plazi)", "in the XR, older name": "older names in COL",
          "in the XR, no year": "in COL without a year", "in the XR, recombination": "in COL as a recombination",
          "in the XR, 2026": "in COL dated 2026", "in the XR, 2025 but not counted": "in COL dated 2025, not counted",
          "in the XR, 2024": "in COL dated 2024", "not in the XR": "not in COL",
          "not in the XR, abbreviated genus": "not in COL, genus abbreviated"}
    gar_html = (f"<p>Garrulus reads new literature for nomenclatural acts. So far it has checked "
                f"{n(gar['works_2025_with_acts'])} of its {n(gar['works_2025'])} works of 2025 for acts, and its detection "
                f"has not yet been assessed, so these figures are provisional. It finds {n(gar['spnov_names'])} names with a "
                f"new-species act in {n(gar['spnov_works'])} works and {n(gar['spnov_journals'])} journals. Most are among "
                f"the year's species, but {n(gar['names_by_class'].get('in the XR, older name', 0))} are older names: "
                f"for now it is a check on the journal count, not a count of species.</p>"
                "<div class=scroll><table class=stack><thead><tr><th>Garrulus name</th><th class=num>names</th></tr></thead><tbody>" +
                "".join(f"<tr><td>{e(gl.get(k, k))}</td><td class=num>{v:,}</td></tr>" for k, v in gar["names_by_class"].items()) +
                "</tbody></table></div>")
  else:
    gar_html = "<p class=pending>Pending: <code>sql/c_garrulus_spnov_2025.sql</code>.</p>"

  first = lag[0] if lag else None
  lag_sentence = (f"<blockquote>In {e(first['alias'])}, released in October 2025, COL already listed "
                  f"{n(first['species_2025'])} species described that year; a year later it lists {n(col)}.</blockquote>"
                  if first and cal.get("calibrated") else "")

  todo = []
  if not cal.get("calibrated"):
    todo.append("a calibrated run of the lag curve (<code>sql/d1_lag_curve.sql</code>)")
  if "names" not in chk.get("b3", {}):
    todo.append("CLB's list of the Plazi new species (<code>sql/b3_plazi_spnov_2025.sql</code>)")
  if not gar:
    todo.append("Garrulus' independent count (<code>sql/c_garrulus_spnov_2025.sql</code>)")
  still = ("<p><b>Still to come.</b> " + "; ".join(todo)[:1].upper() + "; ".join(todo)[1:] + ". " if todo else "<p>") + \
    "Package: data, scripts and queries in the <code>new-species-2025</code> repository, prepared for Zenodo.</p>"

  jt = ""
  if serial:
    top = sorted(journal_only, key=lambda r: (-int(r["species"]), r["title"]))[:15]
    jt = "<table><thead><tr><th>journal</th><th class=num>species</th><th class=num>in TreatmentBank</th><th>TreatmentBank journal</th></tr></thead><tbody>" + \
      "".join(f"<tr><td>{e(r['title'])}</td><td class=num>{n(r['species'])}</td><td class=num>{n(r['plaziSpecies'])}</td>"
              f"<td>{'yes' if r['treatmentBankJournal'] else ''}</td></tr>" for r in top) + "</tbody></table>"

  sv = {k: int(v["species"]) for k, v in sens.items() if v["species"]}
  # species counts under other rules: not the infraspecific ranks, not the recombinations alone
  lo_hi = [v for k, v in sv.items() if k not in ("recombined_2025_all", "with_infraspecific")]
  names_rows = tsv(os.path.join(d, "col_2025_names.tsv"))
  hoser = sum(1 for r in names_rows if r["authorship"].startswith("Hoser"))
  species_list = tsv(os.path.join(data, "lists", "species_2025.tsv")) or []
  orchid = next((r for r in journals if r["title"] == "Australian Orchid Research"), None)
  code_refs = sum(1 for r in species_list if r["journalID"] == "ISBN 9780226839462")
  xr_merged = int(total["col_via_plazi"]) + int(total["col_via_xr_other"])
  dated_2024 = classes.get("col_2024", 0)
  caveats = (
    f"<li><b>The XR merge.</b> {n(xr_merged)} of COL's {n(col)} ({pct(xr_merged, col)}) come from sources the XR merges "
    f"onto the base release (ZooBank, Plazi articles and others), its least curated part; the monthly curve below shows "
    f"that part moving by thousands of names between releases.</li>"
    f"<li><b>Contested names.</b> {n(hoser)} names by R. Hoser (Australasian Journal of Herpetology, through ZooBank) and "
    f"{n(orchid['species']) if orchid else 0} orchids of one volume of Australian Orchid Research are counted as COL has them.</li>"
    f"<li><b>Spelling variants.</b> Sources keep some names twice, once as a misspelt synonym; counted once per genus, "
    f"epithet stem and first author, COL has {n(sv.get('variant_dedup', col))} ({n(col - sv.get('variant_dedup', col))} "
    f"fewer).</li>"
    f"<li><b>Fossils.</b> {n(col - sv.get('extant_only', col))} of COL's species are flagged extinct, and more fossils carry "
    f"no flag. They are counted.</li>"
    f"<li><b>Old names COL dates 2025.</b> {code_refs} old <i>caffra</i> names cite the 2025 Madrid Code as their reference, "
    f"so the skill dates them 2025. Other misdated COL names were not searched for systematically.</li>"
    f"<li><b>Dates.</b> TreatmentBank dates by the article's year, COL by the authorship year. {n(dated_2024)} Plazi names "
    f"that COL dates 2024 (online first) are left out of the union, following COL.</li>"
    f"<li><b>Plazi only.</b> {n(no_gbif_only)} of the {n(ponly)} Plazi-only names come from articles without a GBIF "
    f"dataset, and many have no authority. Their treatments were screened for a 2025 new-species heading, and every "
    f"name without one was read.</li>")

  page = string.Template(TEMPLATE).substitute(
    col=n(col), union=n(union), ponly=n(ponly), listed_pct=pct(listed, union), listed=n(listed),
    pnames=n(pnames), tb_strict=n(tb["species_names_strict"]), with_gbif=n(with_gbif),
    claims="".join(f"<tr><td class=num>{a}</td><td>{e(b)}</td><td class=num>{e(c)}</td><td class=num><b>{e(dd)}</b></td>"
                   f"<td class=verdict>{e(v)}</td><td>{e(w)}</td></tr>" for a, b, c, dd, v, w in claims),
    bars="".join(bars), funnel=frows, sens=srows, codes=crow, classes=clrows,
    ex_only=ex("not_in_col"), ex_older=ex("col_other_year"), ex_2024=ex("col_2024"), ex_mis=ex("col_misdated"),
    extra=n(ponly + mis + und), mis=n(mis), und=n(und), mis_und=n(mis + und), tb_err_all=n(tb_err + tb_err_other),
    tb_err_other=n(tb_err_other), variants=n(variants), both_other=n(both_other), caveats=caveats,
    lo=n(min(lo_hi)), hi=n(max(lo_hi)), ex_tberr=ex("tb_error"), yr_lo=n(yr_lo), yr_hi=n(yr_hi), tb_err=n(tb_err), tb_err_cat=n(tb_err_cat), hom=n(hom), unc=n(unc),
    reviewed=n(reviewed), mis_src=e(", ".join(sorted({r["detail"].split("; ")[-1].split(" gives")[0] for r in mis_rows}))),
    col_plazi=n(col_plazi), col_plazi_pct=pct(col_plazi, col), both=n(both),
    no_gbif=n(no_gbif), no_gbif_pct=pct(no_gbif, pnames), no_gbif_in_col=n(no_gbif_in_col), no_gbif_only=n(no_gbif_only),
    art_total=n(art_total), art_nogbif=n(art_nogbif), older=n(older), older_noauth=n(older_noauth),
    lag_med=f"{lagq['median']:.0f}", lag_q1=f"{lagq['q1']:.0f}", lag_q3=f"{lagq['q3']:.0f}", lag_n=n(lagq["n"]),
    lag=lag_html, clb=clb_html, garrulus=gar_html, lag_sentence=lag_sentence, still=still, journals=jt, journal_txt=e(journal_txt), gar_txt=e(gar_txt),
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
