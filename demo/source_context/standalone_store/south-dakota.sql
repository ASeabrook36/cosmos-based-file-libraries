-- Three point reads in the census25-chg.xlsx partition: active revision, South Dakota row, shared header.
-- The two constants are the application's SHA-256 keys for that workbook and normalized row label.
WITH input(pk, row_hash) AS (VALUES
  ('f93c165ed0c003ea7450f35f52d19f972e932b5466ad6e46da7626cee006dcca',
   '1d3347acc2991c6621c08d9fd8712ce2577dcd17fb59fe0afa25fda58f85dd03')
), records AS MATERIALIZED (
  SELECT CAST(r.body AS TEXT) AS row_doc, CAST(h.body AS TEXT) AS hdr
  FROM input
  JOIN item a ON a.pk = input.pk AND a.id = 'active'
  JOIN item r ON r.pk = a.pk AND r.id = 'rows:' || json_extract(CAST(a.body AS TEXT), '$.revision') || ':' || input.row_hash
  JOIN item h ON h.pk = r.pk AND h.id = json_extract(CAST(r.body AS TEXT), '$.headerId')
  WHERE h.id = 'headers:' || json_extract(CAST(a.body AS TEXT), '$.revision')
    AND json_extract(CAST(r.body AS TEXT), '$.revision') = json_extract(CAST(h.body AS TEXT), '$.revision')
), requested(col, slot) AS (VALUES ('P', 15), ('R', 17))
SELECT col || json_extract(data.value, '$[0]') AS cell,
       json_extract(data.value, '$[1][0]') AS printed_row,
       json_extract(data.value, '$[1][' || slot || ']') AS value,
       json_extract(hdr, '$.labels."' || json_extract(hdr, '$.columns.' || col || '[#-1]') || '"') AS leaf,
       (SELECT group_concat(label, ' > ') FROM (
         SELECT json_extract(hdr, '$.labels."' || step.value || '"') AS label
         FROM json_each(hdr, '$.columns.' || col) step ORDER BY CAST(step.key AS INTEGER)
       )) AS full_header_path,
       (SELECT field.value FROM json_each(hdr, '$.context') ctx, json_each(ctx.value, '$.cells') field
        WHERE json_extract(ctx.value, '$.role') = 'title') AS workbook_title,
       (SELECT field.value FROM json_each(hdr, '$.context') ctx, json_each(ctx.value, '$.cells') field
        WHERE json_extract(ctx.value, '$.role') = 'date') AS printed_release
FROM records, json_each(row_doc, '$.rows') data, requested
ORDER BY slot;
