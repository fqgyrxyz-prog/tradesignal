"""Editorial exchange through the `editorial` branch of the public repository.

The scheduled Claude editor cannot reach the private site, but it can read and push to GitHub. So:
  * this script (run by the Collect workflow, which can reach the site) writes the editing queue
    to <dir>/queue.json, and
  * applies every file the editor pushed to <dir>/outbox/*.json via POST /api/editor/update,
    then deletes the applied files.
The workflow commits and pushes <dir> back to the `editorial` branch.

Usage: python -m tradesignal.editorial <editorial-worktree-dir>
Needs TS_API_BASE and EDITOR_TOKEN; does nothing without EDITOR_TOKEN.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .main_fr import _request

QUEUE_LIMIT, QUEUE_DAYS = 40, 45
MAX_OUTBOX_BYTES = 400_000

README = """# 贸观 editorial exchange (generated, do not edit by hand)

* `queue.json` — records that still need a Chinese title / abstract written by the editor.
  Refreshed by the Collect workflow every 30 minutes.
* `outbox/<UTC timestamp>.json` — the editor's work, in this shape:

```json
{"fr":    [{"document_number": "2026-25275", "title_zh": "…", "abstract_zh": "…"}],
 "items": [{"item_id": "…", "title_zh": "…", "abstract_zh": "…"}]}
```

  The Collect workflow writes these to the site and deletes the file.
  All content here is public government information; never put client information in this branch.
"""


def _clean(entries, key: str) -> list[dict]:
    out = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict) or not isinstance(e.get(key), str) or not isinstance(e.get("title_zh"), str):
            continue
        out.append({key: e[key], "title_zh": e["title_zh"][:200],
                    "abstract_zh": e["abstract_zh"][:1500] if isinstance(e.get("abstract_zh"), str) else None})
    return out


def run(directory: str, api_base: str, token: str, *, api_get=None, post=None) -> dict:
    d = Path(directory)
    api_get = api_get or (lambda path: _request(api_base + path, token=token))
    post = post or (lambda path, body: _request(api_base + path, token=token, body=body))
    applied, rejected, written = [], [], 0
    outbox = d / "outbox"
    for f in sorted(outbox.glob("*.json")) if outbox.exists() else []:
        try:
            if f.stat().st_size > MAX_OUTBOX_BYTES:
                raise ValueError("file too large")
            data = json.loads(f.read_text(encoding="utf-8"))
            body = {"fr": _clean(data.get("fr"), "document_number"), "items": _clean(data.get("items"), "item_id")}
            if body["fr"] or body["items"]:
                res = json.loads(post("/api/editor/update", body))
                written += int(res.get("written", 0))
            f.unlink()
            applied.append(f.name)
        except Exception as e:  # leave the file for inspection, report it
            rejected.append({"file": f.name, "error": f"{type(e).__name__}: {e}"[:200]})
    work = json.loads(api_get(f"/api/editor/work?limit={QUEUE_LIMIT}&days={QUEUE_DAYS}"))
    d.mkdir(parents=True, exist_ok=True)
    (d / "queue.json").write_text(json.dumps(work, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "README.md").write_text(README, encoding="utf-8")
    outbox.mkdir(exist_ok=True)
    (outbox / ".gitkeep").touch()
    return {"applied_files": applied, "rejected_files": rejected, "rows_written": written,
            "queue_fr": len(work.get("fr", [])), "queue_items": len(work.get("items", []))}


def main() -> int:
    base, token = os.environ.get("TS_API_BASE", "").rstrip("/"), os.environ.get("EDITOR_TOKEN", "")
    if not base or not token or len(sys.argv) < 2:
        print("EDITOR_TOKEN not set (or no directory) - editorial exchange skipped.")
        return 0
    print(json.dumps({"editorial": run(sys.argv[1], base, token)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
