-- Customs Bulletin records from the first test runs (2026-12-15): yearly index PDFs taken for issues
-- (…_Index_0.pdf, 2018-2019) and one real issue (Vol. 60, No. 40) stored with a title-casing error.
-- Remove them all; the corrected adapter re-reads the current issues on its next runs.
DELETE FROM item_entities WHERE item_id IN (SELECT item_id FROM items WHERE source_id = 'US-CBP-BULLETIN');
DELETE FROM items WHERE source_id = 'US-CBP-BULLETIN';
