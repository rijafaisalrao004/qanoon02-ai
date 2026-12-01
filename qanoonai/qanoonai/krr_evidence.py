"""
QanoonAI - deterministic Qanun-e-Shahadat evidence auditor.

Scoring is transparent and tunable:
  admissibility (70%) = weighted mean of the applicable article components
        Arts. 73-76 primary vs secondary documents (30)
        Arts. 17 and 79 attestation / witnesses for financial documents (30)
        Art. 164 digital and electronic records (25)
        Art. 17(2)(b) witnesses and corroboration for non-financial facts (15)
  completeness (30%)  = claim-specific checklist of the proof a court expects
  caps: a missing critical item caps the score at 69; a financial claim with no proof of the
        obligation at all caps it at 40.
"""
from __future__ import annotations

from typing import Any, Dict, List, Set, Tuple

from krr_vocab import EVIDENCE_CATALOG

W_ADMISSIBILITY, W_COMPLETENESS = 0.7, 0.3
CAP_CRITICAL, CAP_NO_OBLIGATION_PROOF = 69, 40

# token -> (articles, score, note)
ITEM_INFO: Dict[str, Tuple[List[str], int, str]] = {
    "original_cheque": (["73"], 100, "The original produced in court is primary evidence (Art. 73)."),
    "cheque_return_memo": (["73"], 90, "Proves presentation and dishonour; be ready to prove it through the bank's record or an officer."),
    "written_agreement": (["73", "17", "79"], 90, "Proves the obligation if the original is produced and its execution is proved (Arts. 17, 79)."),
    "agreement_photocopy_only": (["74", "75"], 30, "A photocopy is secondary evidence (Art. 74) and is admitted only if an Art. 76 exception is shown, such as the original being lost or held by the opponent after notice."),
    "promissory_note": (["73", "17", "79"], 90, "A signed promissory note is strong if its execution is proved (Arts. 17, 79)."),
    "receipt": (["73", "17"], 85, "A signed receipt acknowledging the debt is strong once the signature is proved."),
    "legal_notice_copy": (["73"], 80, "Shows a formal demand; keep the postal receipt and acknowledgment card."),
    "attested_by_two_witnesses": (["17", "79"], 100, "Meets the Art. 17(2)(a) attestation standard; plan to call both attesting witnesses (Art. 79)."),
    "attested_by_one_witness": (["17", "79"], 50, "Art. 17(2)(a) expects two men, or one man and two women; one witness leaves a gap."),
    "eyewitnesses": (["17"], 75, "Competent eyewitnesses can prove non-financial facts; list their names and contacts."),
    "bank_transfer_receipt": (["164"], 85, "Shows the money trail; get a bank-certified statement to prove it formally."),
    "bank_statement": (["164"], 90, "A bank-certified statement is strong proof of the money trail."),
    "whatsapp_chats": (["164"], 65, "Admitted at the court's discretion (Art. 164): keep the original phone, show date, time and number, and get certified printouts."),
    "emails": (["164"], 70, "Keep the original mailbox and full headers; printouts alone can be challenged."),
    "sms": (["164"], 60, "Keep the handset and get a certified SMS record from the operator if disputed."),
    "call_recording": (["164"], 55, "Needs the original device and proof that the voice is the accused's."),
    "cctv_footage": (["164"], 65, "Preserve the original recording with its date and time and the custodian who copied it."),
    "screenshots": (["164"], 45, "Screenshots alone are weak: capture date, time and profile link, and keep the original device."),
    "photographs": (["164"], 55, "Keep originals with metadata and a witness who can say what they show."),
    "medico_legal_report": (["17"], 85, "Medical proof of injury is central; the examining doctor may be called."),
    "accused_identity_details": ([], 80, "Lets the police or court trace and summon the accused."),
}

DOC_SCORES = {"original_cheque": 100, "cheque_return_memo": 90, "written_agreement": 90, "promissory_note": 90,
              "receipt": 85, "legal_notice_copy": 80, "agreement_photocopy_only": 30}
WRITING = {"written_agreement", "agreement_photocopy_only", "promissory_note", "receipt"}
DIGITAL = {"bank_transfer_receipt": 85, "bank_statement": 90, "emails": 70, "whatsapp_chats": 65, "sms": 60,
           "call_recording": 55, "cctv_footage": 65, "screenshots": 45, "photographs": 55}
FINANCIAL = {"loan_recovery", "contract_breach", "property_agreement_breach", "bounced_cheque"}
CHAT = {"whatsapp_chats", "emails", "sms", "call_recording"}
TRAIL = {"bank_transfer_receipt", "bank_statement"}

# claim -> [(label, any-of tokens, weight, critical, message if missing)]
CHECKLISTS: Dict[str, List[Tuple[str, Set[str], int, bool, str]]] = {
    "bounced_cheque": [
        ("Original dishonoured cheque", {"original_cheque"}, 25, True, "Keep the original cheque safe: only the original is primary evidence (Art. 73)."),
        ("Bank dishonour memo", {"cheque_return_memo"}, 25, True, "Obtain the bank's return memo: it proves presentation and dishonour."),
        ("Proof of the underlying loan or obligation", WRITING | TRAIL, 25, True, "Show why the cheque was issued: agreement, receipt or a bank-transfer trail."),
        ("Admission or corroboration", CHAT | {"legal_notice_copy"}, 15, False, "Messages or a reply to a legal notice admitting the debt strengthen the case."),
        ("Witnesses", {"attested_by_two_witnesses", "eyewitnesses"}, 10, False, "Identify at least two witnesses to the loan or the cheque handover."),
    ],
    "loan_recovery": [
        ("Written proof of the loan", {"written_agreement", "promissory_note", "receipt"}, 35, False, "A signed receipt, promissory note or agreement is the backbone of a loan claim."),
        ("Money trail", TRAIL, 30, False, "Cash loans without a bank trail are hard to prove: gather any transfer, withdrawal or witness to the handover."),
        ("Admission by the borrower", CHAT, 20, False, "Messages or recordings in which the borrower admits the debt corroborate the claim."),
        ("Witnesses", {"attested_by_two_witnesses", "eyewitnesses"}, 15, False, "Name the people present when the money was handed over or the receipt was signed."),
    ],
    "contract_breach": [
        ("Written contract", {"written_agreement", "promissory_note", "receipt"}, 40, False, "Locate the signed contract or order confirmation."),
        ("Proof of your performance or payment", TRAIL | {"receipt"}, 25, False, "Show what you paid or delivered."),
        ("Correspondence", CHAT, 20, False, "Messages showing the other party's refusal or admission help."),
        ("Witnesses", {"attested_by_two_witnesses", "eyewitnesses"}, 15, False, "Identify witnesses to the agreement."),
    ],
    "property_agreement_breach": [
        ("Original agreement", {"written_agreement"}, 30, True, "Locate the original agreement: a photocopy is only secondary evidence (Art. 74)."),
        ("Attestation by two witnesses", {"attested_by_two_witnesses"}, 25, False, "Art. 17(2)(a) needs two attesting witnesses (or one man and two women); arrange to produce them (Art. 79)."),
        ("Payment trail for the advance", TRAIL | {"receipt"}, 25, False, "Show the advance by bank transfer or a signed receipt."),
        ("Correspondence admitting the deal", CHAT, 20, False, "Messages in which the seller admits the advance or the deal strengthen the claim."),
    ],
    "online_fraud": [
        ("Payment trail", TRAIL, 30, True, "Keep the transfer receipt and get a bank or wallet statement."),
        ("Communications with the accused", CHAT, 25, False, "Preserve the chats with the accused on the original device."),
        ("Proof of the false representation", {"screenshots", "emails", "whatsapp_chats"}, 20, False, "Capture the advert, profile and promise before they are deleted."),
        ("Identity of the accused", {"accused_identity_details"}, 25, True, "Collect the accused's phone number, wallet or bank account title, profile links and CNIC if known so that police or the cybercrime agency can trace him."),
    ],
    "criminal_breach_of_trust": [
        ("Proof of entrustment", WRITING | TRAIL | CHAT, 40, True, "Show that the money or property was entrusted to the accused (agreement, transfer, messages)."),
        ("Proof of misappropriation", {"bank_statement", "emails", "whatsapp_chats", "cctv_footage"}, 30, False, "Statements, accounts or messages showing the diversion of funds."),
        ("Witnesses", {"eyewitnesses", "attested_by_two_witnesses"}, 15, False, "Name witnesses to the entrustment."),
        ("Admission", {"call_recording", "sms", "whatsapp_chats"}, 15, False, "Messages or recordings admitting the use of the funds."),
    ],
    "theft": [
        ("Direct proof of the taking", {"cctv_footage", "photographs", "eyewitnesses"}, 50, True, "CCTV, photographs or an eyewitness to the taking."),
        ("Proof of ownership", {"receipt", "photographs", "written_agreement"}, 25, False, "Receipts or photographs showing the property was yours."),
        ("Corroboration", CHAT | {"bank_statement"}, 25, False, "Messages or records linking the accused to the property."),
    ],
    "criminal_intimidation": [
        ("Record of the threat", CHAT | {"cctv_footage"}, 60, True, "Preserve the messages, call recordings or video containing the threat."),
        ("Witnesses", {"eyewitnesses"}, 40, False, "Name anyone who heard the threat."),
    ],
    "hurt": [
        ("Medico-legal certificate", {"medico_legal_report"}, 50, True, "Get the police letter and a medico-legal examination at a government hospital."),
        ("Eyewitnesses", {"eyewitnesses"}, 30, False, "Name the people who saw the assault."),
        ("Photographs or video", {"photographs", "cctv_footage"}, 20, False, "Photograph the injuries and keep any video."),
    ],
}
CHECKLISTS["cheating"] = CHECKLISTS["online_fraud"]


def _mean(vals: List[float]) -> float:
    return sum(vals) / len(vals) if vals else 0.0


def _grade(score: int) -> str:
    return "Strong" if score >= 80 else "Moderate" if score >= 60 else "Weak, at risk of rejection" if score >= 40 else "Critical gaps"


def audit_evidence(facts: Dict[str, Any], claims: List[str]) -> Dict[str, Any]:
    ev: Set[str] = set(facts.get("evidence_items", []))
    strengths: List[str] = []
    warnings: List[str] = []
    comps: List[Dict[str, Any]] = []

    # per-item rows
    items = []
    for tok in facts.get("evidence_items", []):
        arts, score, note = ITEM_INFO.get(tok, ([], 50, ""))
        rating = "strong" if score >= 80 else "moderate" if score >= 60 else "weak"
        items.append({"token": tok, "label": EVIDENCE_CATALOG[tok][0], "articles": arts, "score": score,
                      "rating": rating, "note": note})
        if score >= 80 and note:
            strengths.append(f"{EVIDENCE_CATALOG[tok][0]}: {note}")

    # 1. documents: primary vs secondary
    docs = {t: s for t, s in DOC_SCORES.items() if t in ev}
    if "written_agreement" in docs:
        docs.pop("agreement_photocopy_only", None)
    c1 = {"key": "docs", "title": "Primary vs secondary documents", "articles": ["72", "73", "74", "75"],
          "applicable": bool(docs), "score": None, "notes": []}
    if docs:
        c1["score"] = round(_mean(list(docs.values())))
        if "agreement_photocopy_only" in docs:
            c1["notes"].append("Warning: a photocopy alone is secondary evidence under Art. 74; bring the original, which is primary evidence under Art. 73.")
            warnings.append("Photocopy alone is secondary evidence under Art. 74; bring the original document (primary evidence, Art. 73). If the other side holds it, serve a notice to produce and keep proof of service (Arts. 76 and 77).")
        else:
            c1["notes"].append("Originals are available: produce them in court as primary evidence (Art. 73).")
    comps.append(c1)

    # 2. attestation of financial documents
    writing = ev & WRITING
    financial = bool(set(claims) & FINANCIAL)
    c2 = {"key": "attestation", "title": "Attestation and witnesses for written obligations", "articles": ["17", "79"],
          "applicable": bool(writing) or financial, "score": None, "notes": []}
    if writing:
        if "attested_by_two_witnesses" in ev:
            c2["score"] = 100
            c2["notes"].append("Attestation by two witnesses meets Art. 17(2)(a); call both to prove execution (Art. 79).")
        elif "attested_by_one_witness" in ev:
            c2["score"] = 50
            c2["notes"].append("Only one attesting witness: Art. 17(2)(a) expects two men, or one man and two women.")
            warnings.append("Agreement attested by one witness only: Art. 17(2)(a) expects two men or one man and two women, and Art. 79 requires the attesting witnesses to be called to prove execution.")
        else:
            c2["score"] = 35
            c2["notes"].append("No attestation reported: a financial document without two attesting witnesses is vulnerable under Arts. 17 and 79.")
            warnings.append("No attesting witnesses reported for the written document: under Arts. 17(2)(a) and 79 the court may refuse to rely on it until two attesting witnesses prove execution.")
    elif financial:
        c2["score"] = 50 if "eyewitnesses" in ev else 20
        c2["notes"].append("No written instrument reported: an oral financial arrangement is hard to prove without witnesses and a money trail.")
        warnings.append("No written agreement or receipt reported: prove the obligation through a bank trail, messages and witnesses (Art. 17).")
    comps.append(c2)

    # 3. digital evidence
    dig = {t: s for t, s in DIGITAL.items() if t in ev}
    c3 = {"key": "digital", "title": "Digital and electronic records", "articles": ["164"],
          "applicable": bool(dig), "score": None, "notes": []}
    if dig:
        c3["score"] = min(100, max(dig.values()) + min(10, 5 * (len(dig) - 1)))
        c3["notes"].append("Art. 164 lets the court admit modern-device evidence at its discretion: preserve originals, metadata and certified printouts.")
        if set(dig) <= {"screenshots", "photographs"}:
            warnings.append("Screenshots or photographs alone are weak under Art. 164: keep the original device and add certified bank or operator records.")
        if "whatsapp_chats" in dig:
            warnings.append("WhatsApp chats: keep the original phone, show sender, date and time, and obtain certified printouts or a forensic extraction before relying on Art. 164.")
    comps.append(c3)

    # 4. witnesses / corroboration for non-financial facts
    c4 = {"key": "witness", "title": "Witnesses and corroboration", "articles": ["17"],
          "applicable": bool(set(claims) & {"theft", "hurt", "criminal_intimidation"}) or "eyewitnesses" in ev
          or "medico_legal_report" in ev, "score": None, "notes": []}
    if c4["applicable"]:
        c4["score"] = 85 if "medico_legal_report" in ev else 75 if "eyewitnesses" in ev else 25
        c4["notes"].append("Outside financial obligations the court may act on one competent witness (Art. 17(2)(b)).")
        if "eyewitnesses" not in ev and "medico_legal_report" not in ev:
            warnings.append("No eyewitness or medical proof reported: identify witnesses by name before filing.")
    comps.append(c4)

    weights = {"docs": 30, "attestation": 30, "digital": 25, "witness": 15}
    live = [c for c in comps if c["applicable"] and c["score"] is not None]
    adm = sum(c["score"] * weights[c["key"]] for c in live) / sum(weights[c["key"]] for c in live) if live else 0.0

    # claim-specific completeness
    merged: Dict[str, Tuple[Set[str], int, bool, str]] = {}
    for cl in claims:
        for label, toks, w, crit, msg in CHECKLISTS.get(cl, []):
            if label not in merged:
                merged[label] = (toks, w, crit, msg)
    rows, got, total, critical_missing = [], 0, 0, []
    for label, (toks, w, crit, msg) in merged.items():
        ok = bool(ev & toks)
        rows.append({"label": label, "weight": w, "met": ok, "critical": crit, "message": msg})
        total += w
        got += w if ok else 0
        if not ok:
            warnings.append(msg)
            if crit:
                critical_missing.append(label)
    comp_pct = round(100 * got / total) if total else None

    if not ev:
        score = 0
        warnings.insert(0, "No evidence was listed: tick what you hold, or describe it in your account.")
    else:
        score = round(W_ADMISSIBILITY * adm + W_COMPLETENESS * comp_pct) if comp_pct is not None else round(adm)
    caps = []
    if critical_missing and score > CAP_CRITICAL:
        score = CAP_CRITICAL
        caps.append(f"Score capped at {CAP_CRITICAL}% because critical proof is missing: {', '.join(critical_missing)}.")
    no_obl = financial and not (ev & (WRITING | TRAIL | CHAT))
    if no_obl and score > CAP_NO_OBLIGATION_PROOF:
        score = CAP_NO_OBLIGATION_PROOF
        caps.append(f"Score capped at {CAP_NO_OBLIGATION_PROOF}% because nothing in writing, no bank trail and no admission proves the obligation.")

    return {
        "score": int(score), "grade": _grade(int(score)), "admissibility": round(adm), "completeness": comp_pct,
        "components": comps, "checklist": rows, "items": items, "caps": caps,
        "strengths": list(dict.fromkeys(strengths)), "warnings": list(dict.fromkeys(warnings)),
        "authority": ["QSO-17", "QSO-72", "QSO-73", "QSO-74", "QSO-75", "QSO-79", "QSO-164"],
    }
