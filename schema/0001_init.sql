-- TradeSignal 2.0 · D1 (SQLite) schema v1
-- All timestamps are ISO-8601 UTC strings ("2026-12-14T13:45:00Z") unless noted.
-- Rule: raw facts (sources/items/item_entities/fr_documents) are written only by collectors;
-- the editorial layer writes only to annotations / event_items suggestions.

-- D1 enforces foreign keys by default; no PRAGMA needed in migrations.

-- 1. Source registry -------------------------------------------------------
CREATE TABLE IF NOT EXISTS sources (
  source_id          TEXT PRIMARY KEY,            -- e.g. US-FR-PI, US-CBP-CSMS
  name               TEXT NOT NULL,
  agency             TEXT,
  country            TEXT NOT NULL,               -- ISO-3166 alpha-2, e.g. US, VN, CN
  level              TEXT NOT NULL CHECK (level IN ('L1','L2','L3','L4','L5','L6')),
  method             TEXT NOT NULL CHECK (method IN ('api','rss','page','email','gdelt')),
  url                TEXT,
  track              TEXT NOT NULL CHECK (track IN ('fast','main')),
  storage_scope      TEXT NOT NULL DEFAULT 'title_link'
                     CHECK (storage_scope IN ('full_text','summary','title_link')),
  default_credibility TEXT NOT NULL CHECK (default_credibility IN ('A1','A2','B1','B2','C','D')),
  interval_minutes   INTEGER NOT NULL DEFAULT 60,
  next_check_at      TEXT,
  last_checked_at    TEXT,
  last_success_at    TEXT,
  last_cursor        TEXT,                        -- incremental cursor (only advanced on success)
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  enabled            INTEGER NOT NULL DEFAULT 1,
  disabled_reason    TEXT,
  notes              TEXT
);

-- 2. Raw items -------------------------------------------------------------
CREATE TABLE IF NOT EXISTS items (
  item_id            TEXT PRIMARY KEY,            -- sha1(canonical_url) or source-native id
  source_id          TEXT NOT NULL REFERENCES sources(source_id),
  canonical_url      TEXT NOT NULL UNIQUE,
  title              TEXT NOT NULL,
  lang               TEXT,                        -- en, zh, vi ...
  published_at       TEXT,                        -- NULL when source gives no reliable time
  published_tz       TEXT,                        -- original timezone label if known
  first_seen_at      TEXT NOT NULL,
  content_hash       TEXT,                        -- fingerprint of title (+ summary)
  title_simhash      TEXT,
  summary            TEXT,                        -- only when storage_scope allows
  credibility        TEXT NOT NULL CHECK (credibility IN ('A1','A2','B1','B2','C','D')),
  relevance          REAL NOT NULL DEFAULT 0,
  relevance_hits     TEXT,                        -- JSON array of matched keywords
  status             TEXT NOT NULL DEFAULT 'active'
                     CHECK (status IN ('active','review','rejected','duplicate')),
  duplicate_of       TEXT REFERENCES items(item_id),
  is_statement       INTEGER NOT NULL DEFAULT 0   -- policy statement, awaiting formal document
);
CREATE INDEX IF NOT EXISTS idx_items_seen      ON items(first_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_published ON items(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_source    ON items(source_id, first_seen_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_status    ON items(status, first_seen_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
  title, summary, content='items', content_rowid='rowid', tokenize='unicode61'
);
CREATE TRIGGER IF NOT EXISTS items_ai AFTER INSERT ON items BEGIN
  INSERT INTO items_fts(rowid, title, summary) VALUES (new.rowid, new.title, new.summary);
END;
CREATE TRIGGER IF NOT EXISTS items_ad AFTER DELETE ON items BEGIN
  INSERT INTO items_fts(items_fts, rowid, title, summary) VALUES ('delete', old.rowid, old.title, old.summary);
END;
CREATE TRIGGER IF NOT EXISTS items_au AFTER UPDATE OF title, summary ON items BEGIN
  INSERT INTO items_fts(items_fts, rowid, title, summary) VALUES ('delete', old.rowid, old.title, old.summary);
  INSERT INTO items_fts(rowid, title, summary) VALUES (new.rowid, new.title, new.summary);
END;

-- 3. Entities --------------------------------------------------------------
CREATE TABLE IF NOT EXISTS item_entities (
  item_id   TEXT NOT NULL REFERENCES items(item_id) ON DELETE CASCADE,
  type      TEXT NOT NULL CHECK (type IN
            ('fr_doc','adcvd_case','itc_case','eapa_case','legal_basis','hts','country','product','agency','stage')),
  value     TEXT NOT NULL,
  snippet   TEXT,
  PRIMARY KEY (item_id, type, value)
);
CREATE INDEX IF NOT EXISTS idx_entities_lookup ON item_entities(type, value);

-- 4. Federal Register documents (public inspection -> published -> corrected / withdrawn)
CREATE TABLE IF NOT EXISTS fr_documents (
  document_number    TEXT PRIMARY KEY,            -- e.g. 2026-23633
  title              TEXT NOT NULL,
  doc_type           TEXT,                        -- Rule, Proposed Rule, Notice, Presidential Document
  agencies           TEXT,                        -- JSON array of agency names
  filing_type        TEXT,                        -- regular | special
  pi_first_seen_at   TEXT,                        -- when our system first saw it on PI
  pi_filed_at        TEXT,                        -- filed_at reported by FR
  pi_pdf_url         TEXT,
  pi_last_seen_at    TEXT,
  scheduled_pub_date TEXT,                        -- publication_date announced on PI (YYYY-MM-DD)
  published_at       TEXT,                        -- actual FR publication date (YYYY-MM-DD)
  published_url      TEXT,
  status             TEXT NOT NULL CHECK (status IN
                     ('pi_regular','pi_special','published','revised','withdrawn','missing_check')),
  trade_relevant     INTEGER NOT NULL DEFAULT 0,
  stage              TEXT,                        -- initiation, prelim, final, admin_review ...
  item_id            TEXT REFERENCES items(item_id),
  updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_frdocs_status ON fr_documents(status, pi_first_seen_at DESC);

CREATE TABLE IF NOT EXISTS fr_document_versions (
  document_number TEXT NOT NULL REFERENCES fr_documents(document_number),
  observed_at     TEXT NOT NULL,
  status          TEXT NOT NULL,
  title           TEXT,
  pdf_url         TEXT,
  note            TEXT,
  PRIMARY KEY (document_number, observed_at)
);

-- 5. Events ----------------------------------------------------------------
CREATE TABLE IF NOT EXISTS events (
  event_id        TEXT PRIMARY KEY,
  title_en        TEXT,
  title_zh        TEXT,
  title_vi        TEXT,
  agency          TEXT,
  countries       TEXT,                           -- JSON array
  products        TEXT,                           -- JSON array
  case_numbers    TEXT,                           -- JSON array
  stage           TEXT,
  state           TEXT NOT NULL CHECK (state IN
                  ('statement','proposed','pre_publication','formal','effective','withdrawn')),
  announced_on    TEXT,
  effective_on    TEXT,
  deadline_on     TEXT,
  first_seen_at   TEXT NOT NULL,
  updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_items (
  event_id    TEXT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
  item_id     TEXT NOT NULL REFERENCES items(item_id) ON DELETE CASCADE,
  method      TEXT NOT NULL CHECK (method IN ('rule','manual','ai_suggestion')),
  confidence  REAL,
  confirmed   INTEGER NOT NULL DEFAULT 0,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (event_id, item_id)
);

-- 6. Editorial layer (only table the editor token may write) -----------------
CREATE TABLE IF NOT EXISTS annotations (
  annotation_id INTEGER PRIMARY KEY AUTOINCREMENT,
  target_type   TEXT NOT NULL CHECK (target_type IN ('item','event')),
  target_id     TEXT NOT NULL,
  title_zh      TEXT,
  title_en      TEXT,
  title_vi      TEXT,
  summary_zh    TEXT,                             -- <= 80 Chinese characters
  importance    INTEGER CHECK (importance BETWEEN 0 AND 100),
  importance_reason TEXT,
  merge_suggestion TEXT,                          -- event_id suggested, if any
  producer      TEXT NOT NULL CHECK (producer IN ('rule','claude','manual')),
  created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_annotations_target ON annotations(target_type, target_id, created_at DESC);

-- 7. Run log ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS runs (
  run_id      TEXT PRIMARY KEY,
  track       TEXT NOT NULL CHECK (track IN ('fast','main','editorial','backfill')),
  source_id   TEXT,
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  read_count  INTEGER DEFAULT 0,
  new_count   INTEGER DEFAULT 0,
  changed_count INTEGER DEFAULT 0,
  filtered_count INTEGER DEFAULT 0,
  error_type  TEXT,
  error_detail TEXT,
  cost_note   TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_source ON runs(source_id, started_at DESC);

-- 8. Watchlists (public facts only: countries, products, HTS, public case numbers)
CREATE TABLE IF NOT EXISTS watchlists (
  watch_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  type       TEXT NOT NULL CHECK (type IN ('country','product','hts','case')),
  value      TEXT NOT NULL,
  threshold  INTEGER NOT NULL DEFAULT 60,
  created_at TEXT NOT NULL,
  UNIQUE (type, value)
);

-- 9. Simple job lock (prevents overlapping runs of the same source)
CREATE TABLE IF NOT EXISTS locks (
  name       TEXT PRIMARY KEY,
  holder     TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
