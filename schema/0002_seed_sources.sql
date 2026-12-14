-- Seed: sources that M1 needs. More sources are added by later migrations after the 4-point check.
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-FR-PI',  'Federal Register Public Inspection', 'Office of the Federal Register', 'US', 'L1', 'api',
  'https://www.federalregister.gov/api/v1/public-inspection-documents/current.json', 'fast', 'full_text', 'A2', 5, 1,
  'Every 5 min 08:40-09:20 America/New_York on weekdays, otherwise every 30 min. Special filings any time.'),
 ('US-FR-DOCS','Federal Register documents (published)', 'Office of the Federal Register', 'US', 'L1', 'api',
  'https://www.federalregister.gov/api/v1/documents.json', 'main', 'full_text', 'A1', 60, 1,
  'Resolves missing_check -> published/withdrawn; daily 7-day backfill.');
