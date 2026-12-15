# 贸观 editorial exchange (generated, do not edit by hand)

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
