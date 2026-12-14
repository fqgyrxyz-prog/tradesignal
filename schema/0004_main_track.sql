-- 0004: fields filled by the main track (Python, GitHub Actions).
-- stage_detail comes from the PDF or the published FR title and is never overwritten by the fast track,
-- which only sees the short public-inspection title.
ALTER TABLE fr_documents ADD COLUMN stage_detail TEXT;        -- e.g. admin_review:final
ALTER TABLE fr_documents ADD COLUMN case_numbers TEXT;        -- JSON array, e.g. ["A-201-830"]
ALTER TABLE fr_documents ADD COLUMN countries TEXT;           -- JSON array of ISO codes
ALTER TABLE fr_documents ADD COLUMN products TEXT;            -- JSON array of product keys
ALTER TABLE fr_documents ADD COLUMN effective_on TEXT;        -- YYYY-MM-DD from "DATES: Applicable/Effective ..."
ALTER TABLE fr_documents ADD COLUMN published_title TEXT;     -- full title once published in the FR
ALTER TABLE fr_documents ADD COLUMN pdf_checked_at TEXT;      -- when the main track read the PI PDF
ALTER TABLE fr_documents ADD COLUMN pdf_error TEXT;           -- last PDF problem, if any
ALTER TABLE fr_documents ADD COLUMN resolve_checked_at TEXT;  -- last published/withdrawn lookup

CREATE INDEX IF NOT EXISTS idx_frdocs_work ON fr_documents(trade_relevant, pdf_checked_at);
