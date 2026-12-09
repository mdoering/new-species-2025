# Species described in 2025: Catalogue of Life and Plazi

Data, scripts and queries behind the figures of the Nature Correspondence "Count the year's new species while the
ink is still wet" (Catalogue of Life × Plazi). Every figure in the letter is reproducible from the files here, with
its counting rules stated below.

## Question

How many species were described in 2025, as known on 2026-12-04 to the Catalogue of Life (COL) and to Plazi's
TreatmentBank, how much of that arrived through TreatmentBank, and how is it spread over groups and journals?

## Sources

| source | version | how it was read |
|---|---|---|
| Catalogue of Life | **COL26.11 XR**, ChecklistBank dataset **317037**, DOI [10.48580/dgzzc](https://doi.org/10.48580/dgzzc), issued 2026-11-20, import attempt 662 | extended ColDP export `a3b25699-2de1-4bc5-a4e7-24a3f822eb6b` (1.26 GB, created 2026-11-27, SHA-256 `50d0c6ed1bdda1a793b189dca8a52aa054312e459fda8e7a7b85305e451095c2`), from `https://api.checklistbank.org/job/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b`. Not in this repository; put it at `clb-exports/`. |
| ChecklistBank API | `d8ef583 2026-12-03` | sectors of 317037, the CLB copies of the Plazi datasets, the taxGroup vocabulary, the name match API (`data/raw/clb/`) |
| Plazi TreatmentBank | statistics API `https://tb.plazi.org/GgServer/{srsStats,dioStats}/stats`, fetched 2026-12-04 15:04 UTC | every query URL with its fetch time is in `data/raw/tb/queries.tsv` |
| GBIF | Plazi HTTP installation `7ce8aef1-9e92-11dc-8740-b8a03c50a999`, 62,324 datasets, fetched 2026-12-04 15:05 UTC | `data/raw/gbif/` |
| Crossref | works API, fetched 2026-12-04 | journal and ISSN of every DOI (`data/raw/crossref/`) |
| Crossref, IPNI, Wikidata, NLM | Crossref works and journal register, IPNI search API, Wikidata SPARQL endpoint, NLM `J_Medline.txt`, fetched 2026-12-08 | full publication records and journal ISSNs for the species and journal lists (`data/raw/lists/`) |
| species-descriptions skill | ChecklistBank backend commit `122e8a205` (`.claude/skills/species-descriptions/`) | copied as `scripts/species_descriptions.py` |
| Garrulus, CLB database | queries in `sql/`, results in `data/raw/garrulus/` and `data/raw/clb/` | run by the ChecklistBank team, 2026-12-04 to 2026-12-07 |

**"Plazi"** means every dataset GBIF's Plazi installation hosts, whoever publishes it (Plazi.org, European Journal of
Taxonomy, ZooKeys, PhytoKeys, MycoKeys, Zoosystema and 27 more), not the Plazi.org publisher alone.

## Counting rules

**COL** (the skill, `scripts/species_descriptions.SKILL.md`): rank species; accepted, provisionally accepted,
synonym and ambiguous synonym; original combinations only (no basionym authorship, no bracketed authorship, no
basionym relation to another name); no replacement names; nomenclatural status not "not established",
"manuscript" or "chresonym"; each scientific name + authorship once; year 2025, taken for zoological and other names
from the authorship, for botanical names from the publication (reference issued, else the citation). The group is
the `clb:taxGroup` ChecklistBank assigns. Fossils are counted (986 names are flagged extinct); the
spread under other rules is in `data/derived/sensitivity.tsv`, among them one count per genus, epithet stem and first
author (spelling variants that sources keep as synonyms) and one without the extinct names.
`scripts/skill_runs.sh` also counts 2015–2025 with the same rules (`data/derived/skill/years_2015_2025`): COL holds
17,905 to 24,314 species a year from 2015 to 2024, more than Li et al. 2025 count, as it includes synonyms,
prokaryotes and fossils.

**Plazi**: treatments in TreatmentBank articles of 2025 (`bib.year=2025`) whose taxonomic status is a spelling of
"new species" (`sp. nov.` and 9 rare variants, `data/raw/tb/status_spellings.json`), at rank species, counted once
per genus + species epithet.

**Reconciliation** (`scripts/reconcile.py`): each Plazi name is compared with all of COL26.11 XR: among COL's 2025
species; in COL with another year; in another genus (a later combination: bracketed or basionym authorship of 2025,
a shared author, the same kingdom); a Latin ending variant; found by the CLB match API; without a year; or not in COL.
For a name not in COL, a COL 2025 name up to two letters away in genus or epithet is noted as a candidate spelling
variant. The 229 Plazi names COL holds with an older year were checked by reading each treatment;
the verdicts are a hand-made input, `data/review/plazi_older_names_review.tsv`: 200 old names TreatmentBank tags
"sp. nov." because of an "n. sp." in quoted older text (reported as
[plazi/community#591](https://github.com/plazi/community/issues/591)), 22 species of 2025 that a COL source dates
earlier, 3 species of 2025 whose names older species already hold (counted as not in COL) and 4 unclear.
The names not in COL and those COL holds without a year were checked the same way, after screening each treatment for
a 2025 new-species heading; the verdicts are in `data/review/plazi_names_review.tsv`: 45 old names or non-names
(catalogue entries, nomina nuda, placeholder genera), 9 spelling variants of COL 2025 species (not counted again),
13 species of 2025 COL holds undated, 3 more homonyms and one wrong CLB match. Both review files are inputs of
`reconcile.py`; a reviewed name that is no longer in its class stops the run.
The **union** (21,617) is every COL 2025 species, the Plazi names not in COL at all (817), the 22 misdated ones and
the 13 undated ones.

**Path into COL**: a COL 2025 name came *via Plazi* when the dataset it was taken from (`sourceID`) is in the Plazi
installation; *via the base release* when a curated checklist of the base release holds it (the XR merges onto the
base, so a name both have counts as base); otherwise *via another XR source* (ZooBank, …).

## Rerun

```sh
# fetches (network), each writes data/raw
python3 -I scripts/gbif_plazi_datasets.py data/raw/gbif
python3 -I scripts/tb_fetch.py data/raw/tb
python3 -I scripts/clb_fetch.py data/raw/clb --release 317037 --gbif data/raw/gbif/plazi_installation_fetch.json --names data/derived/col_2025_names.tsv
curl -s https://api.checklistbank.org/vocab/taxgroup -o data/raw/clb/vocab_taxgroup.json
python3 -I scripts/clb_match.py data/derived/plazi_match_requests.tsv data/raw/clb/match_317037.jsonl.gz
python3 -I scripts/crossref_fetch.py data/derived/col_2025_names.tsv data/derived/plazi_tb_articles.tsv data/raw/crossref/works.jsonl.gz
python3 -I scripts/lists_fetch.py --names data/derived/col_2025_names.tsv --union data/derived/union_2025_names.tsv \
  --plazi data/derived/plazi_2025_names.tsv --journals data/lists/journals_2025.tsv \
  --review data/review/journal_review.tsv --out data/raw/lists
# COL counts with the skill (reads the export zip; asks the CLB API for vocabularies)
sh scripts/skill_runs.sh
# everything in data/derived from data/raw and the export, offline and deterministic
sh scripts/derive.sh
```

All scripts are Python 3 standard library only (tested with 3.13), run with `python3 -I`, paths as arguments.
`clb_match.py` needs `plazi_match_requests.tsv` from a first `reconcile.py` run; a rerun with the cache answers them.

**Other years.** The fetch and derive scripts take `--year` (default 2025), and `skill_runs.sh` and `derive.sh` take
`YEAR` and the directories as environment variables (see their headers): `tb_fetch.py --year 2022` into its own
directory, `YEAR=2022 … sh scripts/skill_runs.sh`, then `YEAR=2022 … sh scripts/derive.sh`. COL26.11 XR serves every
year, as do the ChecklistBank and GBIF fetches. The hand reviews, the SQL checks, Garrulus and the report are made for
2025 only; another year's union is unreviewed unless review files are given.
`lists_fetch.py` searches the journal registers for the titles a previous `lists.py` run left without ISSN; with the
committed caches it fetches nothing and `derive.sh` rebuilds the lists as they are.

The SQL in `sql/` runs in `psql` 14 or later from the repository root (it writes with `COPY … TO STDOUT \g file`):
`00_load_plazi_keys.sql` first, then `b1`–`b3` in the same session on ChecklistBank, `d1_lag_curve.sql` on
ChecklistBank, `c_garrulus_spnov_2025.sql` on Garrulus.

## Claims and the files behind them

| claim | file |
|---|---|
| species of 2025 in COL26.11 XR | `data/derived/col_2025_names.tsv`, `data/derived/skill/*/summary.txt` |
| range under other rules | `data/derived/sensitivity.tsv`, `data/derived/recombined_2025.tsv` |
| Plazi new species of 2025 | `data/derived/plazi_tb_species.tsv`, `plazi_tb_treatments.tsv`, `plazi_tb_summary.json` |
| Plazi names not in COL, union | `data/derived/plazi_2025_names.tsv`, `union_2025_names.tsv`, `reconcile_summary.json` |
| Plazi names COL holds with an older year, reviewed | `data/review/plazi_older_names_review.tsv`, `data/derived/plazi_older_names.tsv` |
| Plazi names not in COL or undated, reviewed | `data/review/plazi_names_review.tsv` |
| path into COL (via Plazi, base, other) | `data/derived/col_2025_paths.tsv` |
| reach of TreatmentBank articles (GBIF, CLB, XR) | `data/derived/plazi_tb_articles.tsv`, `reconcile_summary.json` (`articles_reach`) |
| shares per group and code | `data/derived/breakdown_main.tsv`, `breakdown_taxgroup.tsv`, `breakdown_code.tsv`, `breakdown_taxgroup_code.tsv` |
| journals and publications | `data/lists/journals_2025.tsv`, `data/lists/lists_summary.json`; first pass: `data/derived/journals_first_pass_2025.tsv`, `references_2025.tsv`, `refs_journals_summary.json` |
| CLB's copy of the Plazi datasets | `sql/b1`–`b3` → `data/raw/clb/b*.tsv`, `data/derived/clb_checks.json` |
| lag curve | `sql/d1_lag_curve.sql` → `data/raw/clb/d1_lag_curve.tsv`, `data/derived/clb_checks.json` |
| Garrulus (provisional), journal floor by ISSN | `sql/c_garrulus_spnov_2025.sql` → `data/raw/garrulus/`, `data/derived/garrulus_summary.json` |
| the verification report | `report/index.html` |

## Species and journal lists

`scripts/lists.py` writes two lists for the Correspondence, both in alphabetical order, to `data/lists/`:

- **`species_2025.tsv`**: one row per species of the union (21,617): name, authorship, origin (COL, Plazi only, COL
  misdated, COL undated), taxonomic group, COL's kingdom, phylum, class, order and family (TreatmentBank's for the Plazi-only
  names), COL ID and ChecklistBank URL, TreatmentBank treatment ID and URL, the citation of the original description,
  its DOI and the `journalID` of the journal or book it appeared in. The citation is COL's; else the effective
  publication LPSN gives in COL's remarks; else one formatted from Crossref by DOI; else TreatmentBank's authority and
  journal. `citationFrom` says which. A bacterial species LPSN says was effectively published before 2025 is
  dated 2025 by its validation, so its journal is the IJSEM validation list.
- **`journals_2025.tsv`**: one row per journal, series or monograph: `journalID` (the print ISSN, else another ISSN
  of the journal, `ISBN …` for books, or `X-` and eight hex digits of the SHA-1 of the normalised title when there is
  neither), title, type, all ISSNs, ISBN, publisher, the number of species, publications and Plazi species, whether
  TreatmentBank processes it, how the journal was identified, and the other spellings that were merged into it.

Journals are identified by ISSN wherever one is known: Crossref's record of the DOI, COL's reference, TreatmentBank's
article, IPNI's publication record for botanical abbreviations, NLM's list for PubMed abbreviations, Crossref's journal
register and Wikidata for titles (an exact title or abbreviation match only). Without ISSN, the title is parsed from
the citation. Spellings that no rule resolves were reviewed by hand: `data/review/journal_review.tsv` maps each
variant to its title and type (`journal`, `series`, `monograph`, `drop` for a string that names no journal, `noissn`
for a title a register matched wrongly), and optionally to its ISSNs, the first being the journal's ID, for titles several
journals share ("Conservation", "Ephemera", "Microbe"). A row `doi:<prefix>` assigns every DOI with that prefix to
one journal, ahead of Crossref, whose records for some journals carry another journal's ISSN. A known title is read from a citation only where it starts after
punctuation, so "Journal of Insect Diversity" is not taken for "Diversity".

## Licence

Data (`data/`, `report/`): CC BY 4.0, see [LICENSE-DATA](LICENSE-DATA). Scripts and queries (`scripts/`, `sql/`):
Apache License 2.0, see [LICENSE](LICENSE). The TreatmentBank, GBIF, Crossref and COL records keep their own terms.
