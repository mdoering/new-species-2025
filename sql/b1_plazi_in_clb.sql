-- b1_plazi_in_clb.sql  (after 00_load_plazi_keys.sql, same psql session)
--
-- Feeds: B1, completeness of CLB's copy of the Plazi datasets, and B0.5, which 2025 articles have no merge sector
-- in COL26.11 XR (317037).
-- One row per dataset of the GBIF Plazi installation: is it in CLB, deleted, imported, how many names, and does
-- COL26.11 XR have a sector on it. Output: data/raw/clb/b1_plazi_in_clb.tsv (COPY ... \g needs psql 14 or later)
--
COPY (
  WITH last_import AS (
    SELECT DISTINCT ON (di.dataset_key) di.dataset_key, di.attempt, di.finished, di.name_count, di.format, j.status AS job_status
    FROM dataset_import di
    JOIN dataset d ON d.key = di.dataset_key
    JOIN plazi p ON p.gbif_key = d.gbif_key
    LEFT JOIN job j ON j.key = di.job_key
    ORDER BY di.dataset_key, di.attempt DESC
  ), sectors AS (
    SELECT s.subject_dataset_key, string_agg(DISTINCT s.mode::text, ',') AS modes, count(*) AS n
    FROM sector s WHERE s.dataset_key = 317037
    GROUP BY s.subject_dataset_key
  )
  SELECT p.gbif_key, p.publisher, p.created::date AS gbif_created,
         d.key AS clb_key, d.deleted::date AS clb_deleted, d.attempt AS clb_attempt, d.created::date AS clb_created,
         li.attempt AS last_attempt, li.job_status AS last_status, li.finished::date AS last_finished, li.format,
         li.name_count, s.modes AS xr_sector_modes, s.n AS xr_sectors
  FROM plazi p
  LEFT JOIN dataset d ON d.gbif_key = p.gbif_key
  LEFT JOIN last_import li ON li.dataset_key = d.key
  LEFT JOIN sectors s ON s.subject_dataset_key = d.key
  ORDER BY p.created, p.gbif_key
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/clb/b1_plazi_in_clb.tsv
