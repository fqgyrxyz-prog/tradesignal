"""USITC IDS adapter. The layouts below are SYNTHETIC guesses at the open-data file (the real key names are
confirmed from diagnostics/itc_ids_schema.json after the first live run); investigation numbers are invented."""
import json
from datetime import datetime

from tradesignal.sources import itc_ids

FLAT = [
    {"investigationNumber": "701-TA-808 and 731-TA-1809", "investigationTitle": "Amine Compounds from China",
     "phase": "Preliminary", "institutionDate": "2026-11-20T00:00:00", "investigationType": "Import Injury"},
    {"investigationNumber": "337-TA-1520", "investigationTitle": "Certain Vehicle Space Guards",
     "institutionDate": "2026-12-01", "investigationType": "Unfair Import"},
    {"investigationNumber": "332-610", "investigationTitle": "Nonfat Milk Solids", "institutionDate": "2026-12-05"},
    {"investigationNumber": "731-TA-1123", "investigationTitle": "Steel Wire Garment Hangers from China",
     "institutionDate": "2024-01-17"},
]
NESTED = {"investigations": [
    {"id": 9001, "title": "Paper Plates from Vietnam", "investigationNumber": "731-TA-1900",
     "phases": [{"phaseType": "Preliminary", "startDate": "12/03/2026"}, {"phaseType": "Final", "startDate": None}]},
]}
TODAY = datetime(2026, 12, 15)


def test_flat_layout():
    recs = itc_ids.walk_records(FLAT)
    items = itc_ids.build_items(recs, TODAY)
    titles = [i.title for i in items]
    assert "USITC 337-TA-1520: Certain Vehicle Space Guards" in titles
    assert "USITC 701-TA-808 and 731-TA-1809 (Preliminary): Amine Compounds from China" in titles
    assert not any("Garment Hangers" in t for t in titles)                 # instituted 2024: outside the window
    milk = next(i for i in items if "Milk" in i.title)
    assert milk.relevance == 0.4 and milk.tags == ["factfinding"]          # factfinding kept but hidden
    amine = next(i for i in items if "Amine" in i.title)
    assert amine.published_at == "2026-11-20" and amine.tags == ["adcvd"] and "立案日期：2026-11-20" in amine.summaries["summary_zh"]


def test_nested_phases_inherit_number_and_title():
    items = itc_ids.build_items(itc_ids.walk_records(NESTED), TODAY)
    assert [i.title for i in items] == ["USITC 731-TA-1900 (Preliminary): Paper Plates from Vietnam"]
    assert items[0].published_at == "2026-12-03"


def test_fetch_writes_schema_diagnostics_and_fails_visibly():
    seen = {}
    items = itc_ids.fetch(lambda u: json.dumps(FLAT).encode(), TODAY, diag=lambda n, d: seen.update({n: d}))
    assert items and seen["itc_ids_schema.json"]["records"] == 4 and seen["itc_ids_schema.json"]["with_date"] == 4
    import pytest
    with pytest.raises(ValueError, match="no investigation records"):
        itc_ids.fetch(lambda u: b'{"something": []}', TODAY, diag=lambda n, d: None)


def test_fetch_failure_writes_diag():
    import pytest
    seen = {}
    with pytest.raises(Exception):
        itc_ids.fetch(lambda url: b"<html>Access Denied</html>", diag=lambda n, d: seen.update({n: d}))
    assert "Access Denied" in seen["itc_ids_schema.json"]["head"]
