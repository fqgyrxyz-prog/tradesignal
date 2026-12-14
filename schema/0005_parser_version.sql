-- 0005: remember which PDF parser version produced the PDF-derived fields, so that an improved
-- parser (config/rules.json "pdf_parser_version") re-reads earlier documents automatically.
ALTER TABLE fr_documents ADD COLUMN pdf_parser_version INTEGER NOT NULL DEFAULT 1;
