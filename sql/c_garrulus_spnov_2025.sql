-- c_garrulus_spnov_2025.sql  (psql, Garrulus database, read only)
--
-- Feeds: C, the Garrulus view of 2025 new species. PROVISIONAL: the backfill is incomplete and act detection has not
-- been judged yet (milestone M7), so these are lower bounds for ratios and gaps and never a headline figure.
-- work_name.act_types holds the ActType values (SP_NOV, ...) found for a name in a work; only_reference excludes
-- names that occur only in the bibliography. work_name.usage_id is the CLB match in the current XR (null = none).
-- Outputs (COPY ... \g needs psql 14 or later), run from the repository root:
--   data/raw/garrulus/c0_state.tsv    the XR the matches refer to and the size of the corpus
--   data/raw/garrulus/c1_summary.tsv  names, works, journals with a new species act in 2025
--   data/raw/garrulus/c2_names.tsv    the list, one row per name and work
--   data/raw/garrulus/c3_journals.tsv per journal: works with a new species act, names
-- No user data is read.
--
COPY (
  SELECT (SELECT string_agg(r::text, ' ') FROM xr_release r WHERE current) AS current_xr,
         (SELECT count(*) FROM work) AS works,
         (SELECT count(*) FROM work WHERE year = 2025) AS works_2025,
         (SELECT count(*) FROM work WHERE year = 2025 AND has_acts) AS works_2025_with_acts,
         now() AS queried
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/garrulus/c0_state.tsv

COPY (
  SELECT count(DISTINCT wn.name_string_id) AS names, count(DISTINCT w.id) AS works,
         count(DISTINCT w.source_id) AS journals,
         count(DISTINCT wn.name_string_id) FILTER (WHERE wn.usage_id IS NULL) AS names_not_in_xr
  FROM work_name wn JOIN work w ON w.id = wn.work_id
  WHERE wn.act_types @> '{SP_NOV}' AND w.year = 2025 AND NOT wn.only_reference
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/garrulus/c1_summary.tsv

COPY (
  SELECT ns.name, ns.rank, wn.usage_id, wn.taxgroup, wn.code, wn.mention_count, wn.in_heading,
         w.doi, w.publication_date, w.first_seen_at::date AS first_seen, w.source_id, s.title AS journal, s.issn_l
  FROM work_name wn
  JOIN work w ON w.id = wn.work_id
  JOIN name_string ns ON ns.id = wn.name_string_id
  LEFT JOIN source s ON s.id = w.source_id
  WHERE wn.act_types @> '{SP_NOV}' AND w.year = 2025 AND NOT wn.only_reference
  ORDER BY ns.name, w.doi
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/garrulus/c2_names.tsv

COPY (
  SELECT w.source_id, s.title AS journal, s.issn_l, s.publisher,
         count(DISTINCT w.id) AS works, count(DISTINCT wn.name_string_id) AS names
  FROM work_name wn
  JOIN work w ON w.id = wn.work_id
  LEFT JOIN source s ON s.id = w.source_id
  WHERE wn.act_types @> '{SP_NOV}' AND w.year = 2025 AND NOT wn.only_reference
  GROUP BY 1, 2, 3, 4
  ORDER BY names DESC
) TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true) \g data/raw/garrulus/c3_journals.tsv
