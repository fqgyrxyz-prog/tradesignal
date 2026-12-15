-- New USITC investigations from the official IDS open-data file (public, updated daily).
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-ITC-IDS', 'USITC Investigations Database System (new investigations)', 'U.S. International Trade Commission', 'US', 'L1', 'api',
  'https://ids.usitc.gov/investigations.json', 'main', 'summary', 'A1', 30, 1,
  'AD/CVD (701/731), Section 337, safeguard and factfinding investigations instituted in the last 45 days.');
