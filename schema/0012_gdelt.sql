-- Global trade news through the free GDELT DOC 2.0 API: titles and links only (third-party media).
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('GL-GDELT', 'GDELT DOC 2.0 global news search', 'GDELT Project', 'GL', 'L4', 'gdelt',
  'https://api.gdeltproject.org/api/v2/doc/doc', 'main', 'title_link', 'B2', 30, 1,
  'Five topic queries per run (tariffs, trade remedies, customs/origin, export controls, trade deals); shown only when the title links a trade measure to the United States.');
