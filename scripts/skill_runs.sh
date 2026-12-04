#!/bin/sh
# The COL counts: the species-descriptions skill (backend commit 122e8a205, copied here as species_descriptions.py)
# on the extended ColDP export a3b25699 of COL26.11 XR (317037). The skill reads the dataset metadata and the rank
# and taxGroup vocabularies from api.checklistbank.org, so this needs the network; the names come from the zip.
# Run from the repository root:
#
#   sh scripts/skill_runs.sh
set -eu
COLDP=${COLDP:-clb-exports/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b.zip}
S=data/derived/skill
mkdir -p $S
run() {  # name, extra arguments
  name=$1; shift
  python3 -I scripts/species_descriptions.py 317037 --coldp-zip "$COLDP" --years 2025 --out $S/$name \
    --names $S/$name/names.tsv "$@" > $S/$name/summary.txt 2> $S/$name/log.txt || { cat $S/$name/log.txt; exit 1; }
}
for d in headline accepted_only with_infraspecific; do mkdir -p $S/$d; done
run headline                                     # the headline: species, accepted names and synonyms
run accepted_only --accepted-only
run with_infraspecific --rank species,infraspecific
# the headline names file is the one the reconciliation uses
cmp -s $S/headline/names.tsv data/derived/col_2025_names.tsv && echo "headline names file identical to data/derived/col_2025_names.tsv"
