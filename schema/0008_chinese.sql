-- Chinese display layer: a Chinese title and a short Chinese abstract per item / FR document.
-- zh_method: 'rule' (built from parsed facts), 'mt:<model>' (machine translation), 'failed' (kept in English).
-- zh_version lets the collector redo translations when its method improves.
ALTER TABLE items ADD COLUMN title_zh TEXT;
ALTER TABLE items ADD COLUMN abstract_zh TEXT;
ALTER TABLE items ADD COLUMN zh_method TEXT;
ALTER TABLE items ADD COLUMN zh_version INTEGER;
ALTER TABLE fr_documents ADD COLUMN abstract_en TEXT;   -- the notice's own SUMMARY: paragraph
ALTER TABLE fr_documents ADD COLUMN title_zh TEXT;
ALTER TABLE fr_documents ADD COLUMN abstract_zh TEXT;
ALTER TABLE fr_documents ADD COLUMN zh_method TEXT;
ALTER TABLE fr_documents ADD COLUMN zh_version INTEGER;
