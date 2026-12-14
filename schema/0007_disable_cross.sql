-- 0007: CROSS answered HTTP 403 to automated requests from GitHub Actions on 2026-12-14.
-- The block is respected (no workaround). Origin final determinations still come through the Federal Register.
UPDATE sources SET enabled = 0, consecutive_failures = 0,
       disabled_reason = '2026-12-14: rulings.cbp.gov returned HTTP 403 to automated requests; not worked around'
 WHERE source_id = 'US-CBP-CROSS';
