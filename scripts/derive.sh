#!/bin/sh
# Rebuilds every file in data/derived and data/lists from data/raw and the COL26.11 XR export, without the network.
# Run from the repository root. COLDP defaults to the export a3b25699 in clb-exports/ (see README for its SHA-256).
#
#   sh scripts/derive.sh
#
# data/derived/col_2025_names.tsv is the exception: the species-descriptions skill of the backend repository
# wrote it from the same export (see README); it is an input here.
#
# Another year: YEAR=2022 with its own directories, e.g.
#   YEAR=2022 DERIVED=years/2022/derived TB_RAW=years/2022/raw/tb LISTS=years/2022/lists REVIEW=years/2022/review \
#     SKILL=years/2022/skill JOURNAL_REVIEW=years/journal_review.tsv sh scripts/derive.sh
# DERIVED must hold col_<YEAR>_names.tsv (skill_runs.sh writes it). The review files, the SQL results (clb_checks.py),
# Garrulus and the report belong to 2025: reviews are used where REVIEW has them, the rest runs for 2025 only.
set -eu
COLDP=${COLDP:-clb-exports/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b.zip}
YEAR=${YEAR:-2025}
D=${DERIVED:-data/derived}
R=${RAW:-data/raw}
TB=${TB_RAW:-$R/tb}
L=${LISTS:-data/lists}
V=${REVIEW:-data/review}
S=${SKILL:-$D/skill}
J=${JOURNAL_REVIEW:-$V/journal_review.tsv}
mkdir -p "$D" "$L"

reviews=""
[ -f "$V/plazi_older_names_review.tsv" ] && reviews="--review $V/plazi_older_names_review.tsv"
[ -f "$V/plazi_names_review.tsv" ] && reviews="$reviews --names-review $V/plazi_names_review.tsv"

python3 -I scripts/tb_derive.py "$TB" "$D" --year "$YEAR" > /dev/null
python3 -I scripts/reconcile.py --coldp-zip "$COLDP" --col-names "$D/col_${YEAR}_names.tsv" \
  --tb-species "$D/plazi_tb_species.tsv" --tb-articles "$D/plazi_tb_articles.tsv" \
  --gbif "$R/gbif/plazi_installation_datasets.tsv.gz" --clb "$R/clb" $reviews --out "$D" --year "$YEAR" > /dev/null
python3 -I scripts/breakdown.py --union "$D/union_${YEAR}_names.tsv" --plazi "$D/plazi_${YEAR}_names.tsv" \
  --vocab "$R/clb/vocab_taxgroup.json" --out "$D" --year "$YEAR"
python3 -I scripts/refs_journals.py --names "$D/col_${YEAR}_names.tsv" --union "$D/union_${YEAR}_names.tsv" \
  --plazi "$D/plazi_${YEAR}_names.tsv" --tb-articles "$D/plazi_tb_articles.tsv" \
  --crossref "$R/crossref/works.jsonl.gz" --out "$D" --year "$YEAR" > /dev/null
python3 -I scripts/sensitivity.py --coldp-zip "$COLDP" --names "$D/col_${YEAR}_names.tsv" --skill "$S" --out "$D" \
  --year "$YEAR" > /dev/null
if [ -f "$V/plazi_older_names_review.tsv" ]; then
  python3 -I scripts/older_names.py "$D/plazi_${YEAR}_names.tsv" "$V/plazi_older_names_review.tsv" "$D/plazi_older_names.tsv"
fi
if [ "$YEAR" = 2025 ]; then
  python3 -I scripts/clb_checks.py --raw "$R" --derived "$D" > /dev/null
fi
python3 -I scripts/lists.py --coldp-zip "$COLDP" --derived "$D" --raw "$R" --review "$J" \
  --out "$L" --year "$YEAR" > /dev/null
if [ "$YEAR" = 2025 ]; then
  python3 -I scripts/garrulus_compare.py --raw "$R" --derived "$D" --lists "$L" --coldp-zip "$COLDP" > /dev/null
  python3 -I scripts/report.py data report/index.html
  echo "derived files and report rebuilt"
else
  echo "derived files for $YEAR rebuilt in $D and $L"
fi
