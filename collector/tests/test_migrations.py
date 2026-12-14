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
