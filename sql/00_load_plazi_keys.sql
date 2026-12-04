-- 00_load_plazi_keys.sql  (psql, ChecklistBank database, read only: a standby is fine)
--
-- Loads the GBIF keys of every dataset hosted by the GBIF Plazi HTTP installation
-- (7ce8aef1-9e92-11dc-8740-b8a03c50a999) into a temp table. All b*.sql files run in the same psql session
-- after this one. The key list is data/raw/gbif/plazi_installation_datasets.tsv.gz, written by
-- scripts/gbif_plazi_datasets.py. Run from the repository root:
--
--   gunzip -k data/raw/gbif/plazi_installation_datasets.tsv.gz
--   psql ... -f sql/00_load_plazi_keys.sql -f sql/b1_plazi_in_clb.sql ...
--
CREATE TEMP TABLE plazi (
  gbif_key uuid PRIMARY KEY,
  publisher_key uuid,
  publisher text,
  type text,
  title text,
  created timestamp,
  modified timestamp,
  doi text,
  homepage text
);
\copy plazi FROM 'data/raw/gbif/plazi_installation_datasets.tsv' WITH (FORMAT csv, DELIMITER E'\t', HEADER true, QUOTE E'\b')
ANALYZE plazi;
SELECT count(*) AS plazi_datasets, count(*) FILTER (WHERE created >= '2025-01-01') AS created_since_2025 FROM plazi;
