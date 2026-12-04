-- b2_plazi_status_survey.sql  (after 00_load_plazi_keys.sql, same psql session)
--
-- Feeds: B2, where Plazi feeds put "sp. nov.". Species-rank names of the Plazi datasets created in GBIF since
-- 2025, grouped by import format and the verbatim terms that may carry it. Plazi feeds are ColDP or DwC-A, and
-- CLB does not parse "sp. nov." into name.nom_status, so only the verbatim record has it.
-- Output: data/raw/clb/b2_plazi_status_survey.tsv (COPY ... \g needs psql 14 or later)
--
COPY (
  WITH ds AS (
    SELECT d.key, d.attempt FROM plazi p JOIN dataset d ON d.gbif_key = p.gbif_key
    WHERE p.created >= '2025-01-01' AND d.deleted IS NULL
  )
  SELECT di.format,
         v.terms->>'col:nameStatus'            AS col_name_status,
         v.terms->>'dwc:nomenclaturalStatus'   AS dwc_nom_status,
         coalesce(v.terms->>'col:status', v.terms->>'dwc:taxonomicStatus') AS taxonomic_status,
         left(v.terms->>'dwc:taxonRemarks', 40) AS taxon_remarks,
         n.combination_year,
         count(*) AS names, count(DISTINCT u.dataset_key) AS datasets
  FROM ds
  JOIN dataset_import di ON di.dataset_key = ds.key AND di.attempt = ds.attempt
  JOIN name_usage u ON u.dataset_key = ds.key
  JOIN name n ON n.dataset_key = u.dataset_key AND n.id = u.name_id
  LEFT JOIN verbatim v ON v.dataset_key = u.dataset_key AND v.id = coalesce(u.verbatim_key, n.verbatim_key)
  WHERE n.rank = 'SPECIES'
  GROUP BY 1, 2, 3, 4, 5, 6
  ORDER BY names DESC
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/clb/b2_plazi_status_survey.tsv
