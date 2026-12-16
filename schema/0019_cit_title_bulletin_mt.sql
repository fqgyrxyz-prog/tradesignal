-- 0019 (monitor 2026-12-16):
-- 1. CIT: the court's "This opinion is confidential..." note had been stored as part of the case title; replace it with
--    a short marker the Chinese rule recognises (the collector now does this for new opinions).
UPDATE items SET title = replace(title, ' This opinion is confidential. The public version will be posted as soon as it is available.',
                                 ' (confidential; public version pending)')
 WHERE source_id = 'US-CIT-SLIP' AND title LIKE '% This opinion is confidential. The public version will be posted as soon as it is available.';
-- 2. Customs Bulletin: drop machine-translated Chinese titles (place and firm names were mistranslated); the Claude
--    editor rewrites them, and the original English title shows until then.
UPDATE items SET title_zh = NULL, zh_method = 'editor'
 WHERE doc_kind = 'customs_bulletin' AND zh_method LIKE 'mt:%';
