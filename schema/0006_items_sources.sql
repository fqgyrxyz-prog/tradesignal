-- 0006: generic items from non-FR sources (CSMS, CIT, CROSS) and trilingual summaries.
ALTER TABLE items ADD COLUMN tags TEXT;          -- JSON array, e.g. ["1581(c)"] or ["Origin", "Marking"]
ALTER TABLE items ADD COLUMN extra TEXT;         -- JSON object with source-specific facts (court no., judge, tariffs)
ALTER TABLE items ADD COLUMN doc_kind TEXT;      -- csms | court_opinion | customs_ruling | news ...

-- Template summaries are generated from extracted facts (no translation step), one per language.
ALTER TABLE items ADD COLUMN summary_zh TEXT;
ALTER TABLE items ADD COLUMN summary_en TEXT;
ALTER TABLE items ADD COLUMN summary_vi TEXT;
ALTER TABLE fr_documents ADD COLUMN summary_zh TEXT;
ALTER TABLE fr_documents ADD COLUMN summary_en TEXT;
ALTER TABLE fr_documents ADD COLUMN summary_vi TEXT;

-- The editorial layer (AI, later) writes full-sentence summaries in all three languages.
ALTER TABLE annotations ADD COLUMN summary_en TEXT;
ALTER TABLE annotations ADD COLUMN summary_vi TEXT;

CREATE INDEX IF NOT EXISTS idx_items_kind ON items(doc_kind, first_seen_at DESC);

INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-CBP-CSMS', 'CBP Cargo Systems Messaging Service', 'U.S. Customs and Border Protection', 'US', 'L2', 'rss',
  'https://content.govdelivery.com/accounts/USDHSCBP/widgets/USDHSCBP_WIDGET_2.rss', 'main', 'summary', 'A2', 30, 1,
  'GovDelivery feed behind the CSMS page (last 100 bulletins).'),
 ('US-CIT-SLIP', 'U.S. Court of International Trade slip opinions', 'U.S. Court of International Trade', 'US', 'L2', 'page',
  'https://www.cit.uscourts.gov/content/slip-opinions', 'main', 'title_link', 'A1', 60, 1,
  'Current-year table; one row per slip opinion.'),
 ('US-CBP-CROSS', 'CBP Customs Rulings Online Search System (origin & marking)', 'U.S. Customs and Border Protection', 'US', 'L1', 'api',
  'https://rulings.cbp.gov/', 'main', 'summary', 'A1', 360, 1,
  'Experimental: endpoint shape confirmed on the first GitHub run.');
