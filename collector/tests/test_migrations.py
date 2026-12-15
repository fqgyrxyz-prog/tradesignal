"""Guards for Cloudflare D1 quirks that plain SQLite does not enforce."""
import re
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def test_like_patterns_fit_d1_limit():
    # D1 rejects LIKE/GLOB patterns longer than 50 bytes ("LIKE or GLOB pattern too complex").
    for f in sorted(SCHEMA.glob("*.sql")):
        for pat in re.findall(r"(?:LIKE|GLOB)\s+'((?:[^']|'')*)'", f.read_text(encoding="utf-8"), re.I):
            assert len(pat.encode("utf-8")) <= 50, f"{f.name}: pattern too long for D1: {pat!r}"


def test_migrations_apply_in_order():
    db = sqlite3.connect(":memory:")
    for f in sorted(SCHEMA.glob("*.sql")):
        db.executescript(f.read_text(encoding="utf-8"))
    cols = {r[1] for r in db.execute("PRAGMA table_info(fr_documents)")}
    assert {"heading", "subject", "relevance"} <= cols


def test_every_seeded_source_is_really_inserted():
    """INSERT OR IGNORE silently skips rows that break a CHECK constraint (found 2026-12-15 with method 'pdf');
    every source an adapter uses must exist, or its items fail the foreign key at ingest."""
    from tradesignal import main_sources
    db = sqlite3.connect(":memory:")
    for f in sorted(SCHEMA.glob("*.sql")):
        db.executescript(f.read_text(encoding="utf-8"))
    have = {r[0] for r in db.execute("SELECT source_id FROM sources")}
    for sid, _ in main_sources.ALL_ADAPTERS:
        assert sid in have, f"source {sid} missing from the seeded sources table"
    for sql in SCHEMA.glob("*.sql"):
        for sid in re.findall(r"\('((?:US|CN|VN)-[A-Z0-9-]+)',", sql.read_text(encoding="utf-8")):
            assert sid in have, f"{sql.name}: seed row {sid} was skipped (CHECK constraint?)"
