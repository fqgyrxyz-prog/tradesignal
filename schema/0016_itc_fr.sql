-- 0016: ids.usitc.gov answered HTTP 403 to GitHub Actions on 2026-12-15. The block is respected (no workaround).
-- New USITC cases are read from the Federal Register instead (official API, USITC notices announcing new cases).
UPDATE sources SET enabled = 0, consecutive_failures = 0,
       disabled_reason = '2026-12-15: ids.usitc.gov returned HTTP 403 to automated requests; not worked around'
 WHERE source_id = 'US-ITC-IDS';
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-ITC-FR', 'USITC new cases (Federal Register notices)', 'U.S. International Trade Commission', 'US', 'L1', 'api',
  'https://www.federalregister.gov/agencies/international-trade-commission', 'main', 'summary', 'A1', 30, 1,
  'USITC notices of the last 45 days that institute AD/CVD, Section 337, five-year review, safeguard or 332 cases, and 337 complaints received.');
