"""Single entry point for the scheduled main track: Federal Register first, then other sources.

Usage: python -m tradesignal.main
"""
from __future__ import annotations

import json
import os
import sys
import traceback

from . import main_fr, main_sources, main_zh


def main() -> int:
    base, token = os.environ.get("TS_API_BASE", "").rstrip("/"), os.environ.get("INGEST_TOKEN", "")
    if not base or not token:
        print("TS_API_BASE / INGEST_TOKEN not set - nothing to do.")
        return 0
    out = {}
    try:
        out["federal_register"] = main_fr.run(base, token)
    except Exception as e:
        traceback.print_exc()
        out["federal_register"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    out.update(main_sources.run(base, token))
    try:
        out["chinese"] = main_zh.run(base, token)
    except Exception as e:
        traceback.print_exc()
        out["chinese"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
