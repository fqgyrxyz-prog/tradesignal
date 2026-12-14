-- 0003: store the FR category heading separately and stop mislabelling AD/CVD notices as "investigation".
-- Background: the first live run (2026-12-14) showed PI titles like
--   "Antidumping or Countervailing Duty Investigations, Orders, or Reviews: <product> from <country>".
-- Note: D1 limits LIKE patterns to 50 bytes, so prefix tests use instr(...) = 1.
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
 WHERE instr(title, 'Antidumping or Countervailing Duty Investigations, Orders, or Reviews:') = 1;

UPDATE fr_documents
   SET heading = 'Sales at Less Than Fair Value; Determinations, Investigations, etc.',
       subject = trim(substr(title, length('Sales at Less Than Fair Value; Determinations, Investigations, etc.:') + 1)),
       stage = 'adcvd'
 WHERE instr(title, 'Sales at Less Than Fair Value; Determinations, Investigations, etc.:') = 1;

UPDATE fr_documents
   SET heading = 'Investigations; Determinations, Modifications, and Rulings, etc.',
       subject = trim(substr(title, length('Investigations; Determinations, Modifications, and Rulings, etc.:') + 1)),
       stage = CASE WHEN instr(lower(title), 'products containing') > 0 OR instr(title, '337-TA-') > 0 THEN 'section_337' ELSE NULL END
 WHERE instr(title, 'Investigations; Determinations, Modifications, and Rulings, etc.:') = 1;

UPDATE fr_documents
   SET heading = 'Agency Information Collection Activities; Proposals, Submissions, and Approvals',
       subject = trim(substr(title, length('Agency Information Collection Activities; Proposals, Submissions, and Approvals:') + 1)),
       stage = NULL, relevance = 'low', trade_relevant = 0
 WHERE instr(title, 'Agency Information Collection Activities') = 1;

UPDATE fr_documents SET subject = title WHERE subject IS NULL;
UPDATE fr_documents SET stage = 'section_232' WHERE instr(subject, 'Section 232') = 1;
UPDATE fr_documents SET stage = NULL WHERE stage = 'investigation' AND heading IS NULL AND instr(subject, 'Section 232') <> 1;
