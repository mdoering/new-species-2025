-- d1_lag_curve.sql  (psql, ChecklistBank database, read only: a standby is fine)
--
-- Feeds: D, the lag curve: how many species described in 2025 (and 2024 for comparison) each monthly COL XR
-- knows, from COL25.10 XR (Oct 2025) to COL26.11 XR (317037, Nov 2026).
--
-- Applies the rules of the species-descriptions skill in SQL, as the older extended exports lack clb:taxGroup:
--   species rank; accepted, provisionally accepted, synonym and ambiguous synonym;
--   nomenclatural status not "not established", "manuscript" or "chresonym";
--   original combinations only: no basionym authors or year, authorship not starting with "(", no basionym
--   relation to another name, not a replacement name (nomen novum); some authorship present;
--   each scientific name + authorship once;
--   year: botanical names by their reference's year, then the last year in the reference's citation, then the
--   authorship year; all other names by the authorship year, then the reference's year, then its citation.
--   reference.year is filled from CSL issued only, so the citation fallback is needed: without it the first
--   run gave 20,000 for 317037, 765 short of the skill, nearly all of them botanical names dated by citation.
-- Calibration: the row for 317037 must lie within 1% of the skill's 20,765 (data/derived/col_2025_names.tsv).
-- Remaining differences: the skill decides a name without code by its taxGroup, this query treats it as
-- non-botanical; the skill keeps the first of several usages with the same name and authorship, this query the
-- earliest year.
-- Output: data/raw/clb/d1_lag_curve.tsv (COPY ... \g needs psql 14 or later)
--
COPY (
  WITH rel(key, alias) AS (VALUES
    (312578, 'COL25.10 XR'), (313100, 'COL25.11 XR'), (313531, 'COL25.12 XR'), (313811, 'COL26.1 XR'),
    (314231, 'COL26.2 XR'), (314774, 'COL26.3 XR'), (314965, 'COL26.4 XR'), (315192, 'COL26.5 XR'),
    (315557, 'COL26.6 XR'), (315834, 'COL26.7 XR'), (316165, 'COL26.8 XR'), (316441, 'COL26.9 XR'),
    (316691, 'COL26.10 XR'), (317037, 'COL26.11 XR')
  ), c AS (
    SELECT rel.key, n.scientific_name, coalesce(n.authorship, '') AS authorship,
           (s.mode = 'MERGE') AS merged,
           CASE WHEN n.code = 'BOTANICAL'
                THEN coalesce(r.year, (regexp_match(r.citation, '.*\m(1[5-9]\d\d|20\d\d)\M'))[1]::int,
                              substring(n.combination_year FROM '\d{4}')::int)
                ELSE coalesce(substring(n.combination_year FROM '\d{4}')::int, r.year,
                              (regexp_match(r.citation, '.*\m(1[5-9]\d\d|20\d\d)\M'))[1]::int) END AS year
    FROM rel
    JOIN name_usage u ON u.dataset_key = rel.key
    JOIN name n ON n.dataset_key = u.dataset_key AND n.id = u.name_id
    LEFT JOIN reference r ON r.dataset_key = n.dataset_key AND r.id = n.published_in_id
    LEFT JOIN sector s ON s.dataset_key = u.dataset_key AND s.id = u.sector_key
    WHERE n.rank = 'SPECIES'
      AND u.status IN ('ACCEPTED', 'PROVISIONALLY_ACCEPTED', 'SYNONYM', 'AMBIGUOUS_SYNONYM')
      AND (n.nom_status IS NULL OR n.nom_status NOT IN ('NOT_ESTABLISHED', 'MANUSCRIPT', 'CHRESONYM'))
      AND coalesce(array_length(n.basionym_authors, 1), 0) = 0
      AND coalesce(array_length(n.basionym_ex_authors, 1), 0) = 0
      AND n.basionym_year IS NULL
      AND coalesce(n.authorship, '') NOT LIKE '(%'
      AND (coalesce(n.authorship, '') <> '' OR coalesce(array_length(n.combination_authors, 1), 0) > 0)
      -- only names that can be dated 2024 or 2025: keeps the join small
      AND (n.combination_year ~ '202[45]' OR n.combination_year IS NULL)
      AND NOT EXISTS (SELECT 1 FROM name_rel nr WHERE nr.dataset_key = n.dataset_key AND nr.name_id = n.id
                      AND ((nr.type = 'BASIONYM' AND nr.related_name_id <> n.id) OR nr.type = 'REPLACEMENT_NAME'))
  ), d AS (
    SELECT key, scientific_name, authorship, min(year) AS year, bool_and(merged) AS merged
    FROM c GROUP BY 1, 2, 3
  )
  SELECT d.key AS release, rel.alias, ds.issued,
         count(*) FILTER (WHERE year = 2025) AS species_2025,
         count(*) FILTER (WHERE year = 2025 AND merged) AS species_2025_xr_merged,
         count(*) FILTER (WHERE year = 2024) AS species_2024,
         count(*) FILTER (WHERE year = 2024 AND merged) AS species_2024_xr_merged
  FROM d JOIN rel ON rel.key = d.key JOIN dataset ds ON ds.key = d.key
  GROUP BY 1, 2, 3
  ORDER BY ds.issued
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/clb/d1_lag_curve.tsv
