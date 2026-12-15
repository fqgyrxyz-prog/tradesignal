-- 0018: the first US-ITC-FR run (2026-12-15) missed USITC notices titled "Notice of Receipt of Complaint; ..."
-- and kept the notice type in one title written with a comma. Remove the records so the next run stores them again
-- with the corrected parser (docket numbers, complaint subjects, DN numbers).
DELETE FROM item_entities WHERE item_id IN (SELECT item_id FROM items WHERE source_id = 'US-ITC-FR');
DELETE FROM items WHERE source_id = 'US-ITC-FR';
