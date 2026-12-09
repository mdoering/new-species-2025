#!/bin/sh
# The COL counts: the species-descriptions skill (backend commit 122e8a205, copied here as species_descriptions.py)
# on the extended ColDP export a3b25699 of COL26.11 XR (317037). The skill reads the dataset metadata and the rank
# and taxGroup vocabularies from api.checklistbank.org, so this needs the network; the names come from the zip.
# Run from the repository root:
#
#   sh scripts/skill_runs.sh
#
# Another year: YEAR=2022 SKILL=years/2022/skill DERIVED=years/2022/derived sh scripts/skill_runs.sh writes the
# year's runs and its names file DERIVED/col_2022_names.tsv (the years 2015-2025 run is made for 2025 only).
set -eu
COLDP=${COLDP:-clb-exports/a3b25699-2de1-4bc5-a4e7-24a3f822eb6b.zip}
YEAR=${YEAR:-2025}
D=${DERIVED:-data/derived}
S=${SKILL:-$D/skill}
mkdir -p "$S"
run() {  # name, extra arguments
  name=$1; shift
  mkdir -p "$S/$name"
  python3 -I scripts/species_descriptions.py 317037 --coldp-zip "$COLDP" --out "$S/$name" \
    "$@" > "$S/$name/summary.txt" 2> "$S/$name/log.txt" || { cat "$S/$name/log.txt"; exit 1; }
}
run headline --years "$YEAR" --names "$S/headline/names.tsv"     # the headline: species, accepted names and synonyms
run accepted_only --years "$YEAR" --names "$S/accepted_only/names.tsv" --accepted-only
run with_infraspecific --years "$YEAR" --names "$S/with_infraspecific/names.tsv" --rank species,infraspecific
if [ "$YEAR" = 2025 ]; then
  # the same rules for the years before: how COL's counts compare with published yearly rates (no names file)
  run years_2015_2025 --years 2015-2025
fi
# the headline names file is the one the reconciliation uses
if [ -f "$D/col_${YEAR}_names.tsv" ]; then
  cmp -s "$S/headline/names.tsv" "$D/col_${YEAR}_names.tsv" && echo "headline names file identical to $D/col_${YEAR}_names.tsv"
else
  cp "$S/headline/names.tsv" "$D/col_${YEAR}_names.tsv" && echo "headline names file copied to $D/col_${YEAR}_names.tsv"
fi
