-- b3_plazi_spnov_2025.sql  (after 00_load_plazi_keys.sql, same psql session)
--
-- Feeds: B3, CLB's copy of the Plazi new species of 2025, a second opinion on the TreatmentBank API list (B0)
-- and the place to see which of them reached COL26.11 XR (317037).
-- Species-rank names in the Plazi datasets created in GBIF since 2025 whose verbatim record marks them as new
-- (col:nameStatus or dwc:nomenclaturalStatus like "sp. nov.", "sp. n.", "n. sp.", "new species") and whose
-- combination year is 2025. One row per name usage; the reconciliation dedups on name and authorship, since the
-- same species can be treated in several articles. Check b2 first: if the survey shows the marker in another
-- term, widen the WHERE clause.
-- Postgres regular expressions mark word boundaries with \m and \M (\b is a backspace): the first run used \b and
-- returned no rows.
-- Output: data/raw/clb/b3_plazi_spnov_2025.tsv (COPY ... \g needs psql 14 or later)
--
COPY (
  WITH ds AS (
    SELECT d.key, d.gbif_key, d.issued, d.attempt, p.publisher, p.created::date AS gbif_created
    FROM plazi p JOIN dataset d ON d.gbif_key = p.gbif_key
    WHERE p.created >= '2025-01-01' AND d.deleted IS NULL
  ), xr AS (
    SELECT DISTINCT subject_dataset_key FROM sector WHERE dataset_key = 317037 AND mode = 'MERGE'
  )
  SELECT ds.key AS clb_key, ds.gbif_key, ds.publisher, ds.gbif_created, ds.issued,
         u.id AS usage_id, u.status, n.scientific_name, n.authorship, n.genus, n.specific_epithet,
         n.combination_year, n.code,
         coalesce(v.terms->>'col:nameStatus', v.terms->>'dwc:nomenclaturalStatus') AS verbatim_status,
         coalesce(v.terms->>'col:kingdom', v.terms->>'dwc:kingdom') AS kingdom,
         coalesce(v.terms->>'col:phylum', v.terms->>'dwc:phylum') AS phylum,
         coalesce(v.terms->>'col:class', v.terms->>'dwc:class') AS class,
         coalesce(v.terms->>'col:order', v.terms->>'dwc:order') AS "order",
         coalesce(v.terms->>'col:family', v.terms->>'dwc:family') AS family,
         coalesce(u.link, v.terms->>'col:link', v.terms->>'dc:references') AS link,
         r.citation AS reference, r.csl->>'DOI' AS reference_doi, r.csl->>'container-title' AS journal,
         (xr.subject_dataset_key IS NOT NULL) AS has_xr_merge_sector
  FROM ds
  JOIN name_usage u ON u.dataset_key = ds.key
  JOIN name n ON n.dataset_key = u.dataset_key AND n.id = u.name_id
  LEFT JOIN verbatim v ON v.dataset_key = u.dataset_key AND v.id = coalesce(u.verbatim_key, n.verbatim_key)
  LEFT JOIN reference r ON r.dataset_key = n.dataset_key AND r.id = n.published_in_id
  LEFT JOIN xr ON xr.subject_dataset_key = ds.key
  WHERE n.rank = 'SPECIES'
    AND n.combination_year = '2025'
    AND coalesce(v.terms->>'col:nameStatus', v.terms->>'dwc:nomenclaturalStatus', '')
        ~* '(\msp(ec)?\.? ?(nov|n)\M|\mn(ov)?\.? ?sp\M|new species)'
  ORDER BY n.scientific_name, ds.key
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/clb/b3_plazi_spnov_2025.tsv
