-- CBP Customs Bulletin and Decisions (weekly PDF): one record per issue plus one per CBP notice.
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-CBP-BULLETIN', 'CBP Customs Bulletin and Decisions', 'U.S. Customs and Border Protection', 'US', 'L1', 'page',
  'https://www.cbp.gov/trade/rulings/bulletin-decisions', 'main', 'summary', 'A1', 30, 1,
  'Weekly issue PDFs; CBP notices (ruling revocations/modifications, lever-rule, broker notices) extracted per notice. Disable if the site answers 403.');
