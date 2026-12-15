-- White House presidential actions and fact sheets (official RSS feeds) and USTR press releases (public list page).
-- Only trade-related White House releases are stored; titles get Chinese from the Claude editor.
INSERT OR IGNORE INTO sources (source_id, name, agency, country, level, method, url, track, storage_scope,
                               default_credibility, interval_minutes, enabled, notes)
VALUES
 ('US-WH', 'White House presidential actions and fact sheets (trade-related)', 'The White House', 'US', 'L1', 'rss',
  'https://www.whitehouse.gov/presidential-actions/', 'main', 'summary', 'A1', 30, 1,
  'Executive orders, proclamations, memoranda and fact sheets with a trade term in the title, or two in the text.'),
 ('US-USTR-PRESS', 'USTR press releases', 'Office of the United States Trade Representative', 'US', 'L1', 'page',
  'https://ustr.gov/about-us/policy-offices/press-office/press-releases', 'main', 'title_link', 'A2', 30, 1,
  'Title, date and link from the press-release list; op-eds and travel notes hidden by default.');
