#!/bin/sh
# Rebuilds every file in data/derived and data/lists from data/raw and the COL26.11 XR export, without the network.
# Run from the repository root. COLDP defaults to the export a3b25699 in clb-exports/ (see README for its SHA-256).
#
#   sh scripts/derive.sh
#
# data/derived/col_2025_names.tsv is the exception: the species-descriptions skill of the backend repository
# wrote it from the same export (see README); it is an input here.
set -eu
COLDP=${COLDP:-clb-exports/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b.zip}
D=data/derived
R=data/raw

python3 -I scripts/tb_derive.py $R/tb $D > /dev/null
python3 -I scripts/reconcile.py --coldp-zip "$COLDP" --col-names $D/col_2025_names.tsv \
  --tb-species $D/plazi_tb_species.tsv --tb-articles $D/plazi_tb_articles.tsv \
  --gbif $R/gbif/plazi_installation_datasets.tsv.gz --clb $R/clb --review data/review/plazi_older_names_review.tsv \
  --names-review data/review/plazi_names_review.tsv --out $D > /dev/null
python3 -I scripts/breakdown.py --union $D/union_2025_names.tsv --plazi $D/plazi_2025_names.tsv \
  --vocab $R/clb/vocab_taxgroup.json --out $D
python3 -I scripts/refs_journals.py --names $D/col_2025_names.tsv --union $D/union_2025_names.tsv \
  --plazi $D/plazi_2025_names.tsv --tb-articles $D/plazi_tb_articles.tsv \
  --crossref $R/crossref/works.jsonl.gz --out $D > /dev/null
python3 -I scripts/sensitivity.py --coldp-zip "$COLDP" --names $D/col_2025_names.tsv --out $D > /dev/null
python3 -I scripts/older_names.py $D/plazi_2025_names.tsv data/review/plazi_older_names_review.tsv $D/plazi_older_names.tsv
python3 -I scripts/clb_checks.py --raw $R --derived $D > /dev/null
python3 -I scripts/lists.py --coldp-zip "$COLDP" --derived $D --raw $R --review data/review/journal_review.tsv \
  --out data/lists > /dev/null
python3 -I scripts/garrulus_compare.py --raw $R --derived $D --lists data/lists --coldp-zip "$COLDP" > /dev/null
python3 -I scripts/report.py data report/index.html
echo "derived files and report rebuilt"
