"""Editorial exchange through the `editorial` branch of the public repository.

The scheduled Claude editor can neither reach the private site nor push to GitHub (organisation policy).
It reads the queue anonymously from the public `editorial` branch and writes its work into the user's
local repository folder (editorial/outbox/*.json on main), which the user pushes with GitHub Desktop.
  * this script (run by the Collect workflow, which can reach the site) writes the editing queue
    to <worktree>/queue.json on the `editorial` branch, and
  * applies every outbox file from the main checkout that is not yet listed in <worktree>/applied.json.
The workflow commits and pushes <worktree> back to the `editorial` branch.

Usage: python -m tradesignal.editorial <editorial-worktree-dir> <main-checkout-outbox-dir>
Needs TS_API_BASE and EDITOR_TOKEN; does nothing without EDITOR_TOKEN.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from .main_fr import _request

QUEUE_LIMIT, QUEUE_DAYS = 40, 90   # the site lists 90 days; older first-run backlog must reach the editor too
MAX_OUTBOX_BYTES = 400_000

README = """# 贸观 editorial exchange (generated, do not edit by hand)

* `queue.json` — records that still need a Chinese title / abstract written by the editor.
  Refreshed by the Collect workflow every 30 minutes.
* `applied.json` — outbox files already written to the site.
* `health.json` — source status, errors and new records of the last 24 hours (for the monitoring task).
* The editor's work lives on **main** in `editorial/outbox/<UTC timestamp>.json`, in this shape:

```json
{"fr":    [{"document_number": "2026-25275", "title_zh": "…", "abstract_zh": "…"}],
 "items": [{"item_id": "…", "title_zh": "…", "abstract_zh": "…"}]}
```

  The Collect workflow writes each file to the site once and records it in `applied.json`.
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


def run(directory: str, api_base: str, token: str, outbox_dir: str | None = None, *, api_get=None, post=None) -> dict:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    applied_file = d / "applied.json"
    try:
        done = set(json.loads(applied_file.read_text(encoding="utf-8")))
    except Exception:
        done = set()
    api_get = api_get or (lambda path: _request(api_base + path, token=token))
    post = post or (lambda path, body: _request(api_base + path, token=token, body=body))
    applied, rejected, written = [], [], 0
    outbox = Path(outbox_dir) if outbox_dir else d / "outbox"
    for f in sorted(outbox.glob("*.json")) if outbox.exists() else []:
        if f.name in done:
            continue
        try:
            if f.stat().st_size > MAX_OUTBOX_BYTES:
                raise ValueError("file too large")
            data = json.loads(f.read_text(encoding="utf-8"))
            body = {"fr": _clean(data.get("fr"), "document_number"), "items": _clean(data.get("items"), "item_id")}
            if body["fr"] or body["items"]:
                res = json.loads(post("/api/editor/update", body))
                written += int(res.get("written", 0))
            applied.append(f.name)
            done.add(f.name)
        except Exception as e:  # leave the file for inspection, report it
            rejected.append({"file": f.name, "error": f"{type(e).__name__}: {e}"[:200]})
    work = json.loads(api_get(f"/api/editor/work?limit={QUEUE_LIMIT}&days={QUEUE_DAYS}"))
    applied_file.write_text(json.dumps(sorted(done), ensure_ascii=False, indent=0), encoding="utf-8")
    (d / "queue.json").write_text(json.dumps(work, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "README.md").write_text(README, encoding="utf-8")
    try:                                       # operational health for the monitoring task (public facts only)
        (d / "health.json").write_text(json.dumps(json.loads(api_get("/api/editor/health")), ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    except Exception as e:
        (d / "health.json").write_text(json.dumps({"error": f"{type(e).__name__}: {e}"[:300]}), encoding="utf-8")
    diag_src = Path(os.environ.get("TS_DIAG_DIR", Path(tempfile.gettempdir()) / "tradesignal-diag"))
    if diag_src.is_dir():                      # collector diagnostics (public page structure only), for the developer
        (d / "diagnostics").mkdir(exist_ok=True)
        for f in diag_src.glob("*.json"):
            if f.stat().st_size < 200_000:
                (d / "diagnostics" / f.name).write_bytes(f.read_bytes())
    return {"applied_files": applied, "rejected_files": rejected, "rows_written": written,
            "queue_fr": len(work.get("fr", [])), "queue_items": len(work.get("items", []))}


def main() -> int:
    base, token = os.environ.get("TS_API_BASE", "").rstrip("/"), os.environ.get("EDITOR_TOKEN", "")
    if not base or not token or len(sys.argv) < 2:
        print("EDITOR_TOKEN not set (or no directory) - editorial exchange skipped.")
        return 0
    outbox = sys.argv[2] if len(sys.argv) > 2 else None
    print(json.dumps({"editorial": run(sys.argv[1], base, token, outbox)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
