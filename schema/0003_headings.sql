-- 0003: store the FR category heading separately and stop mislabelling AD/CVD notices as "investigation".
-- Background: the first live run (2026-12-14) showed PI titles like
--   "Antidumping or Countervailing Duty Investigations, Orders, or Reviews: <product> from <country>".
-- Stage detection now runs on the part after the heading only (see config/rules.json fr_title_headings).
ALTER TABLE fr_documents ADD COLUMN heading TEXT;
ALTER TABLE fr_documents ADD COLUMN subject TEXT;
ALTER TABLE fr_documents ADD COLUMN relevance TEXT;

-- Reclassify rows written by the first run, keeping their first-seen timestamps.
UPDATE fr_documents SET relevance = 'agency' WHERE relevance IS NULL;

UPDATE fr_documents
   SET heading = 'Antidumping or Countervailing Duty Investigations, Orders, or Reviews',
       subject = trim(substr(title, length('Antidumping or Countervailing Duty Investigations, Orders, or Reviews:') + 1)),
       stage = 'adcvd'
 WHERE title LIKE 'Antidumping or Countervailing Duty Investigations, Orders, or Reviews:%';

UPDATE fr_documents
   SET heading = 'Sales at Less Than Fair Value; Determinations, Investigations, etc.',
       subject = trim(substr(title, length('Sales at Less Than Fair Value; Determinations, Investigations, etc.:') + 1)),
       stage = 'adcvd'
 WHERE title LIKE 'Sales at Less Than Fair Value; Determinations, Investigations, etc.:%';

UPDATE fr_documents
   SET heading = 'Investigations; Determinations, Modifications, and Rulings, etc.',
       subject = trim(substr(title, length('Investigations; Determinations, Modifications, and Rulings, etc.:') + 1)),
       stage = CASE WHEN lower(title) LIKE '%products containing%same%' OR title LIKE '%337-TA-%' THEN 'section_337' ELSE NULL END
 WHERE title LIKE 'Investigations; Determinations, Modifications, and Rulings, etc.:%';

UPDATE fr_documents
   SET heading = 'Agency Information Collection Activities; Proposals, Submissions, and Approvals',
       subject = trim(substr(title, length('Agency Information Collection Activities; Proposals, Submissions, and Approvals:') + 1)),
       stage = NULL, relevance = 'low', trade_relevant = 0
 WHERE title LIKE 'Agency Information Collection Activities%';

UPDATE fr_documents SET subject = title WHERE subject IS NULL;
UPDATE fr_documents SET stage = 'section_232' WHERE subject LIKE 'Section 232%';
UPDATE fr_documents SET stage = NULL WHERE stage = 'investigation' AND heading IS NULL AND subject NOT LIKE 'Section 232%';
