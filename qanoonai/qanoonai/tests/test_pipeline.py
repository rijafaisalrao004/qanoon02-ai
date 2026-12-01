"""
Run with `pytest -q` or `python tests/test_pipeline.py`. No network, no API key and no web framework needed:
the whole neuro-symbolic pipeline runs offline through the built-in extractor.
"""
import io
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.pop("GEMINI_API_KEY", None)  # force the offline extractor

from krr_engine import analyze  # noqa: E402
from krr_vocab import normalize_facts  # noqa: E402
from pdf_export import build_pdf  # noqa: E402
from pipeline import run_case  # noqa: E402
from retriever import get_kb  # noqa: E402
from samples import get_samples  # noqa: E402

TODAY = date(2026, 11, 29)
PLACEHOLDER = re.compile(r"\[|\]|\{|\}|INSERT|OTHERPARTY|lorem", re.I)


def _case(sample_id):
    s = next(x for x in get_samples(TODAY) if x["id"] == sample_id)
    return run_case(s["story"], None, TODAY)


def _ids(res):
    return {s["id"]: s for s in res["analysis"]["sections"]}


def test_cheque_sample_is_dual_remedy():
    r = _case("cheque")
    a = r["analysis"]
    assert a["track"] == "hybrid_civil_and_criminal" and a["dual_remedy"]["active"]
    assert {"PPC-489F", "CPC-O37"} <= set(_ids(r))
    assert a["limitation"]["status"] == "within" and a["limitation"]["period_years"] == 3
    assert a["evidence"]["score"] >= 80
    assert [d["kind"] for d in r["drafts"]] == ["legal_notice", "fir_application"]
    c = _ids(r)["PPC-489F"]["classification"]
    assert c["cognizable"] is True and c["bailable"] is False and c["prohibitory_clause"] is False


def test_fraud_sample_routes_to_section_22a():
    r = _case("fraud")
    s = _ids(r)
    assert r["analysis"]["track"] == "criminal"
    assert s["PPC-420"]["role"] == "primary" and s["CrPC-22A"]["role"] == "primary"
    assert r["analysis"]["status"] == "police_refused_fir"
    assert [d["kind"] for d in r["drafts"]] == ["section_22a_petition"]
    assert "Section 22-A" in r["drafts"][0]["text"] or "Sections 22-A" in r["drafts"][0]["text"]


def test_property_sample_flags_secondary_evidence_and_attestation():
    r = _case("property")
    e = r["analysis"]["evidence"]
    text = " ".join(e["warnings"])
    assert r["analysis"]["track"] == "civil" and e["score"] < 70
    assert "Art. 74" in text and "Art. 17" in text
    assert {"SRA-12", "CPC-O39", "CPC-9", "QSO-164"} <= set(r["refs"])


def test_barred_sample_is_time_barred():
    r = _case("barred")
    lim = r["analysis"]["limitation"]
    assert lim["status"] == "expired" and lim["days_remaining"] < 0
    assert [d["kind"] for d in r["drafts"]] == ["time_barred_notice"]
    assert {"LA-3", "CPC-O7R11"} <= set(_ids(r))
    assert any(l["id"] == "ICA-25" for l in lim["lifelines"])
    assert "time-barred" in r["analysis"]["headline"]


def test_every_citation_is_grounded_and_drafts_have_no_placeholders():
    for sid in ("cheque", "fraud", "property", "barred"):
        r = _case(sid)
        assert r["citation_audit"]["unverified"] == [] and r["citation_audit"]["verified"] >= 1
        for d in r["drafts"]:
            assert not PLACEHOLDER.search(d["text"]), (sid, PLACEHOLDER.search(d["text"]).group(0))
            assert len(d["blocks"]) > 8


def test_limitation_math():
    def st(date_iso):
        f = normalize_facts({"claim_types": ["bounced_cheque"], "incident_date": date_iso, "evidence_items": []}, TODAY)
        return analyze(f, get_kb(), TODAY)["limitation"]
    assert st("2023-01-10")["status"] == "expired"
    assert st("2026-03-01")["status"] == "within"
    near = st("2024-04-15")
    assert near["status"] == "approaching" and near["days_remaining"] == (date(2027, 4, 15) - TODAY).days


def test_input_guard():
    f = normalize_facts({"claim_types": ["bounced_cheque", "made_up"], "evidence_items": ["whatsapp_chats", "magic_wand"],
                         "incident_date": "2031-01-01", "amount_pkr": "250000", "city": "lahore",
                         "police_or_court_status": "nonsense"}, TODAY)
    assert f["claim_types"] == ["bounced_cheque"] and f["evidence_items"] == ["whatsapp_chats"]
    assert f["incident_date"] is None and f["amount_pkr"] == 250000
    assert f["city"] == "Lahore" and f["province"] == "Punjab" and f["police_or_court_status"] == "not_started"


def test_citation_guard_rejects_llm_legal_claims():
    kb = get_kb()
    assert kb.narrative_is_clean("I lent him money and he did not repay it.")
    assert not kb.narrative_is_clean("This offence falls under Section 420 of the penal code.")
    assert not kb.narrative_is_clean("Dear [INSERT NAME]")


def test_retrieval_finds_the_right_statute():
    kb = get_kb()
    assert kb.search("cheque dishonoured bounced")[0][0]["id"] in ("PPC-489F", "CPC-O37")
    assert kb.search("police refused fir justice of the peace")[0][0]["id"] == "CrPC-22A"
    assert kb.audit_ids(["PPC-489F", "PPC-9999"])["unverified"] == ["PPC-9999"]


def test_pdf_export_roundtrip():
    from pypdf import PdfReader
    r = _case("cheque")
    d = r["drafts"][0]
    pdf = build_pdf(d["title"], d["blocks"])
    assert pdf[:4] == b"%PDF"
    text = " ".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)
    assert "LEGAL NOTICE" in text and "489-F" in text


def test_drafts_leave_out_self_damaging_statements():
    r = _case("property")
    text = " ".join(d["text"] for d in r["drafts"])
    assert "photocopy of it" not in text and "I fear" not in text and "My name is" not in text
    assert "From: Usman Tariq" in text and "5 marla house" in text


def test_user_name_hint_and_no_chopped_sentences():
    story = "On 3 March 2024 I lent PKR 200,000 to my neighbour Sana Gul. She signed a receipt and promised to repay by June 2024. She has not paid."
    r = run_case(story, {"user_name": "Sara Khan", "city": "Peshawar"}, TODAY)
    text = r["drafts"][0]["text"]
    assert r["facts"]["parties"]["user_name"] == "Sara Khan" and "From: Sara Khan" in text
    from krr_vocab import fit_sentences
    long = " ".join(f"Sentence number {i} says something about the dispute." for i in range(60))
    cut = fit_sentences(long, 900)
    assert len(cut) <= 900 and cut.endswith(".") and "Sentence number 1 " in cut


def test_magistrate_complaint_path_builds():
    from drafting import build_drafts
    r = _case("cheque")
    analysis = dict(r["analysis"], draft_plan=[{"kind": "magistrate_complaint", "primary": True}])
    drafts, audit = build_drafts(r["facts"], analysis, get_kb(), None, TODAY)
    assert drafts[0]["kind"] == "magistrate_complaint" and "CrPC-200" in drafts[0]["cited"] and audit["unverified"] == []
    assert not PLACEHOLDER.search(drafts[0]["text"])


def test_loan_limitation_uses_the_most_cautious_start():
    f = normalize_facts({"claim_types": ["loan_recovery"], "transaction_date": "2023-12-01", "due_date": "2025-06-01",
                         "evidence_items": ["receipt"]}, TODAY)
    lim = analyze(f, get_kb(), TODAY)["limitation"]
    assert lim["operative"]["article"] == "LA-ART57" and lim["expiry_date"] == "2026-12-01"
    assert lim["status"] == "approaching" and lim["days_remaining"] == 2
    assert any("less cautious" in n for n in lim["notes"])


def test_cheque_limitation_uses_article_64a_and_warns_about_cheque_date():
    f = normalize_facts({"claim_types": ["bounced_cheque"], "incident_date": "2026-03-01", "evidence_items": []}, TODAY)
    lim = analyze(f, get_kb(), TODAY)["limitation"]
    assert lim["operative"]["article"] == "LA-ART64A" and lim["status"] == "within"
    assert any("date written on the cheque" in n for n in lim["notes"]) and "LA-ART73" in lim["authority"]


def test_documents_evidence_cites_articles_72_to_77():
    r = _case("property")
    assert {"QSO-72", "QSO-73", "QSO-74", "QSO-75"} <= set(r["refs"])
    assert "Arts. 76 and 77" in " ".join(r["analysis"]["evidence"]["warnings"])


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print("FAIL", name, "->", type(exc).__name__, exc)
    sys.exit(1 if failed else 0)
