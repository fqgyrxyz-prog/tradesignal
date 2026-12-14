import json
from pathlib import Path

from tradesignal.entities import detect_stage, extract_entities
from tradesignal.fr_pi import diff_against_state, parse_current, resolve_missing
from tradesignal.normalize import canonical_url, near_duplicate, to_utc_iso

FIX = Path(__file__).parent / "fixtures" / "pi_current_sample.json"


def load_docs():
    return {d.document_number: d for d in parse_current(json.loads(FIX.read_text(encoding="utf-8")))}


# --- FR public inspection -------------------------------------------------------------

def test_relevance_filter():
    docs = load_docs()
    assert docs["2099-90001"].relevance == "agency"      # ITA
    assert docs["2099-90002"].relevance == "agency"      # USITC
    assert docs["2099-90003"].relevance == "agency"      # CBP via agency_names fallback
    assert docs["2099-90004"].relevance == "none"        # NOAA, even though under Commerce
    assert docs["2099-90005"].relevance == "none"        # FMCSA
    assert docs["2099-90006"].relevance == "keyword"     # Presidential, "imports"
    assert docs["2099-90007"].relevance == "agency"      # BIS


def test_filing_type_status():
    docs = load_docs()
    assert docs["2099-90001"].status == "pi_regular"
    assert docs["2099-90002"].status == "pi_special"


def test_stage_detection():
    docs = load_docs()
    assert docs["2099-90001"].stage == {"proceeding": "admin_review", "phase": "preliminary"}
    assert docs["2099-90002"].stage == {"proceeding": "investigation", "phase": "initiation"}
    assert detect_stage("Certain Quartz Surface Products From Vietnam: Final Determination of Circumvention Inquiry") == \
        {"proceeding": "circumvention", "phase": "final"}
    assert detect_stage("Certain Lithium Batteries; Institution of Investigation Under Section 337")["proceeding"] == "section_337"
    assert detect_stage("Antidumping or Countervailing Duty Order, Finding, or Suspended Investigation; Opportunity To Request Administrative Review")["phase"] == "opportunity"


def test_title_entities():
    docs = load_docs()
    ents = {(e.type, e.value) for e in docs["2099-90002"].entities}
    assert ("country", "CN") in ents and ("country", "VN") in ents
    assert ("product", "furniture") in ents
    ents1 = {(e.type, e.value) for e in docs["2099-90001"].entities}
    assert ("country", "VN") in ents1 and ("product", "steel") in ents1


def test_diff_new_revised_missing():
    docs = list(load_docs().values())
    stored = {
        "2099-90001": {"title": docs[0].title, "status": "pi_regular"},
        "2099-90002": {"title": "Old title", "status": "pi_special"},
        "2099-80000": {"title": "Gone from PI", "status": "pi_regular"},
        "2099-70000": {"title": "Already published", "status": "published"},
    }
    kinds = {(c.document_number, c.kind) for c in diff_against_state(docs, stored)}
    assert ("2099-90003", "new") in kinds
    assert ("2099-90002", "revised") in kinds
    assert ("2099-80000", "missing_check") in kinds
    assert not any(n == "2099-90001" for n, _ in kinds)
    assert not any(n == "2099-70000" for n, _ in kinds)


def test_resolve_missing():
    assert resolve_missing({"publication_date": "2099-01-06"}, "2099-01-06", "2099-01-06") == "published"
    assert resolve_missing(None, "2099-01-06", "2099-01-08") == "missing_check"   # within grace
    assert resolve_missing(None, "2099-01-06", "2099-01-10") == "withdrawn"
    assert resolve_missing(None, None, "2099-01-10") == "missing_check"


# --- Entities on body text --------------------------------------------------------------

def test_entities_from_text():
    text = ("Commerce (case number A-552-801) and the ITC (Inv. No. 731-TA-1234) ... "
            "CBP initiated EAPA Case Number 7890 ... subject merchandise under HTSUS 9403.20.0050 "
            "and heading 9401 ... measures under Section 232 and IEEPA. FR Doc. 2026-23633 Filed.")
    ents = {(e.type, e.value) for e in extract_entities(text)}
    assert ("adcvd_case", "A-552-801") in ents
    assert ("itc_case", "731-TA-1234") in ents
    assert ("eapa_case", "7890") in ents
    assert ("hts", "9403.20.0050") in ents
    assert ("hts", "9401") in ents
    assert ("legal_basis", "Section 232") in ents
    assert ("legal_basis", "IEEPA") in ents
    assert ("fr_doc", "2026-23633") in ents


def test_country_word_boundaries():
    ents = {(e.type, e.value) for e in extract_entities("Indiana manufacturers and Thailand exporters")}
    assert ("country", "IN") not in ents          # "Indian" must not fire inside "Indiana"
    assert ("country", "TH") in ents
    zh = {(e.type, e.value) for e in extract_entities("美国对越南家具发起反倾销调查")}
    assert ("country", "VN") in zh and ("product", "furniture") in zh


# --- Normalisation ------------------------------------------------------------------------

def test_canonical_url():
    a = canonical_url("http://www.example.com/news/item/?utm_source=x&b=2&a=1#top")
    assert a == "https://example.com/news/item?a=1&b=2"


def test_near_duplicate():
    assert near_duplicate("US launches antidumping probe into Vietnamese furniture imports",
                          "US launches antidumping probe into Vietnamese furniture imports - Reuters")
    assert not near_duplicate("US launches antidumping probe into Vietnamese furniture imports",
                              "Commerce issues final results on Chinese steel nails")


def test_to_utc_iso():
    assert to_utc_iso("2099-01-05T08:45:00.000-05:00") == "2099-01-05T13:45:00Z"
    assert to_utc_iso("20991205T101500Z") == "2099-12-05T10:15:00Z"
    assert to_utc_iso("2099-01-05T08:45:00") is None   # no timezone: do not guess
    assert to_utc_iso(None) is None


def test_near_duplicate_variants():
    assert near_duplicate("美国对越南家具发起反倾销调查", "美国对越南家具发起反倾销调查 | 新华网")
    assert near_duplicate("Mỹ điều tra chống bán phá giá đồ gỗ Việt Nam", "Mỹ điều tra chống bán phá giá đồ gỗ Việt Nam - VnExpress")
    assert not near_duplicate("美国对越南家具发起反倾销调查", "美国商务部公布钢钉终裁结果")


# --- Rules against the first live run (2026-12-14) ------------------------------------------

LIVE = Path(__file__).parent / "fixtures" / "pi_live_20261214.json"


def live_docs():
    return {d.document_number: d for d in parse_current(json.loads(LIVE.read_text(encoding="utf-8")))}


def test_live_relevance_and_noise():
    docs = live_docs()
    low = {n for n, d in docs.items() if d.relevance == "low"}
    assert low == {"2026-25309", "2026-25319", "2026-25321", "2026-25325"}   # information-collection notices
    assert all(d.relevance != "none" for d in docs.values())
    assert docs["2026-25322"].relevance == "agency"                           # CITA now a trade agency


def test_live_stage_no_false_investigation():
    docs = live_docs()
    for n in ("2026-25274", "2026-25275", "2026-25276", "2026-25279", "2026-25372", "2026-25375"):
        assert docs[n].stage == {"proceeding": "adcvd", "phase": None}, n   # phase only in the PDF
    assert docs["2026-25277"].stage["proceeding"] == "adcvd"
    assert docs["2026-25318"].stage["proceeding"] == "section_337"
    assert docs["2026-25552"].stage["proceeding"] == "section_232"
    assert docs["2026-25447"].stage["proceeding"] is None


def test_live_subject_and_countries():
    docs = live_docs()
    d = docs["2026-25274"]
    assert d.heading.startswith("Antidumping or Countervailing")
    assert d.subject == "Carbon and Certain Alloy Steel Wire Rod from Mexico"
    countries = lambda n: {e.value for e in docs[n].entities if e.type == "country"}
    assert countries("2026-25274") == {"MX"}
    assert countries("2026-25275") == {"KR"}
    assert countries("2026-25276") == {"CN"}
    assert countries("2026-25398") == {"IN", "KR"}
    assert countries("2026-25372") == {"CA"}
    assert "solar" in {e.value for e in docs["2026-25374"].entities if e.type == "product"}
    assert "batteries" in {e.value for e in docs["2026-25552"].entities if e.type == "product"}
