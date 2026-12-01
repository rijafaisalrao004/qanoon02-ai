"""
QanoonAI - court-ready draft generator.

Structure and every statute citation are deterministic: citations are pulled from the knowledge
base by entry id. The facts section is either Gemini-written (checked by the citation guard) or
built from the extracted facts. Drafts state only what the person told us: no invented requests,
documents or residences. Drafts contain no fill-in-the-blank placeholders; where the person's
name is unknown, standard wording ("the Petitioner", "Signature of the Applicant") is used.
PECA offences are deliberately left out of police and court drafts: they belong with the
federal cybercrime agency and are shown in the roadmap instead.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from krr_vocab import EVIDENCE_CATALOG, fmt_date, money, parse_iso

TITLES = {
    "legal_notice": "Legal Notice: 14-Day Demand",
    "time_barred_notice": "Settlement Notice and Acknowledgment of Debt",
    "fir_application": "Application to the SHO for Registration of FIR (s.154 CrPC)",
    "magistrate_complaint": "Complaint before the Magistrate (s.200 CrPC)",
    "section_22a_petition": "Petition before the Justice of the Peace (ss.22-A/22-B CrPC)",
}
SUMMARIES = {
    "legal_notice": "Formal notice demanding payment or performance within 14 days, citing the applicable provisions.",
    "time_barred_notice": "A demand that does not rely on a suit and invites the debtor to sign a fresh written acknowledgment.",
    "fir_application": "Written information for the police station asking that an FIR be registered.",
    "magistrate_complaint": "Complaint for non-cognizable offences, filed directly before the Magistrate.",
    "section_22a_petition": "Petition to the Sessions Judge as Justice of the Peace directing the SHO to register the FIR.",
}
LEGAL_POS = {
    "PPC-489F": "the issuance of the cheque towards repayment of a loan or obligation, which stood dishonoured on presentation, constitutes an offence under {c}",
    "CPC-O37": "the said cheque is a bill of exchange and the amount is recoverable by a summary suit under {c}",
    "PPC-420": "the said acts amount to cheating and dishonestly inducing the delivery of property, punishable under {c}",
    "PPC-406": "the dishonest misappropriation of property entrusted to the accused is punishable under {c}",
    "PPC-403": "in the alternative, the dishonest misappropriation of property is punishable under {c}",
    "PPC-379": "the dishonest taking of my property without consent is punishable under {c}",
    "PPC-506": "the threats extended to me amount to criminal intimidation punishable under {c}",
    "PPC-337": "the injuries caused to me are punishable under {c}",
    "SRA-12": "I am entitled to seek specific performance of the agreement under {c}, with refund of the advance as alternative relief",
    "CPC-O39": "I shall apply for a temporary injunction under {c} to restrain any sale or transfer of the property",
}
ENCLOSABLE = ("document", "digital", "expert")  # witnesses, attestation and identity details are not enclosures


def _join(items: List[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " and " + items[-1]


def _ensure_period(s: str) -> str:
    s = s.strip()
    return s if not s or s[-1] in ".!?" else s + "."


# Sentences that must not travel into a document sent to the other side or filed in court:
# identity and residence (printed elsewhere), fears and speculation, and weaknesses in our own evidence.
_NOT_FOR_DRAFTS = re.compile(
    r"\b(my name is|i live in|i am from|i fear|i am afraid|i worry|i am worried|i think|i believe|i suspect|maybe|perhaps|"
    r"photo ?copy|only one witness|no witness|never filed|did not file|have not filed)\b", re.I)


def _clean_account(text: str) -> str:
    sentences = re.findall(r"[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$", text or "")
    kept = [s.strip() for s in sentences if not _NOT_FOR_DRAFTS.search(s)]
    return " ".join(kept) if kept else (text or "")


def _enclosures(facts: Dict[str, Any]) -> List[str]:
    return [EVIDENCE_CATALOG[t][0] for t in facts["evidence_items"] if EVIDENCE_CATALOG[t][1] in ENCLOSABLE]


def _mentioned(d: Optional[date], text: str) -> bool:
    """True if the date (or just its month and year) is already stated in the text."""
    return bool(d) and (fmt_date(d) in text or f"{calendar.month_name[d.month]} {d.year}" in text)


def _fallback_paragraphs(facts: Dict[str, Any], opp: str) -> List[str]:
    claims, amt = facts["claim_types"], facts.get("amount_pkr")
    memo = "cheque_return_memo" in facts["evidence_items"]
    summary = _ensure_period(_clean_account(facts.get("incident_summary") or ""))
    out: List[str] = [summary] if summary else []
    if amt and f"{amt:,}" not in summary:
        out.append(f"The amount involved in this matter is {money(amt)}.")
    trx, inc, due = (parse_iso(facts.get(k)) for k in ("transaction_date", "incident_date", "due_date"))
    bits = []
    if trx and not _mentioned(trx, summary):
        bits.append(f"the transaction took place on {fmt_date(trx)}")
    if due and not _mentioned(due, summary):
        bits.append(f"payment or performance was due on {fmt_date(due)}")
    if inc and inc != trx and not _mentioned(inc, summary):
        bits.append(f"the cause of action arose on {fmt_date(inc)}")
    if bits:
        out.append(_ensure_period("As per my records, " + _join(bits)))
    if "bounced_cheque" in claims:
        out.append(f"{opp} issued a cheque towards repayment of the said amount, and the cheque was dishonoured on presentation to the bank"
                   + (", as recorded in the bank's return memo." if memo else "."))
    if "property_agreement_breach" in claims:
        out.append(f"{opp} has failed to perform the agreement and to complete the transfer of the property.")
    elif "online_fraud" in claims or "cheating" in claims:
        out.append(f"I submit that the representations made to me were false and that {opp} dishonestly induced me to part with my money.")
    elif "loan_recovery" in claims or "contract_breach" in claims:
        out.append(f"{opp} has failed to pay the amount due.")
    if "criminal_breach_of_trust" in claims:
        out.append(f"The money or property was entrusted to {opp}, who dishonestly misappropriated it.")
    if "theft" in claims:
        out.append("The property was taken from me without my consent.")
    if "criminal_intimidation" in claims:
        out.append(f"{opp} threatened me in order to cause alarm.")
    if "hurt" in claims:
        out.append(f"{opp} caused me bodily injury.")
    return out


def _legal_paragraph(analysis: Dict[str, Any], kb, prong: Optional[str], cited: List[str]) -> Optional[str]:
    parts = []
    for s in analysis["sections"]:
        if s["id"] in LEGAL_POS and s["role"] in ("primary", "alternative", "supplementary") and (prong is None or s["prong"] == prong):
            parts.append(LEGAL_POS[s["id"]].format(c=kb.cite(s["id"])))
            cited.append(s["id"])
    return ("In view of the above, " + "; and ".join(parts) + ".") if parts else None


def _numbered(paras: List[str]) -> List[Dict[str, str]]:
    return [{"t": "para", "x": f"{i}. {_ensure_period(p)}"} for i, p in enumerate(paras, 1)]


def _text(blocks: List[Dict[str, str]]) -> str:
    out: List[str] = []
    prev = None
    for b in blocks:
        x = b["x"]
        if b["t"] in ("court", "title") and x:
            x = x.upper()
        if b["t"] == "rule":
            x = "-" * 60
        sep = "\n" if (prev == "meta" and b["t"] == "meta") or (prev == "right" and b["t"] == "right") else "\n\n"
        out.append((sep if out else "") + x)
        prev = b["t"]
    return "".join(out).strip() + "\n"


def _finish(kind: str, blocks: List[Dict[str, str]], cited: List[str], primary: bool) -> Dict[str, Any]:
    blocks.append({"t": "rule", "x": ""})
    blocks.append({"t": "note", "x": "Generated by QanoonAI on the facts you provided. This is legal information and drafting assistance, not legal advice: have a licensed Advocate review it before use."})
    for b in blocks:
        b["x"] = re.sub(r"OTHERPARTY|[\[\]]|<<|>>", "", b["x"])
    return {"id": kind, "kind": kind, "title": TITLES[kind], "summary": SUMMARIES[kind], "primary": primary,
            "blocks": blocks, "text": _text(blocks), "cited": sorted(set(cited))}


def build_drafts(facts: Dict[str, Any], analysis: Dict[str, Any], kb, narrative: Optional[List[str]],
                 today: date) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    p = facts["parties"]
    uname, opp_name = p.get("user_name"), p.get("opposing_party")
    where = facts.get("city") or "the concerned district"
    claims = analysis["claim_types"]
    prop = "property_agreement_breach" in claims
    today_s = fmt_date(today)
    what = money(facts.get("amount_pkr"))
    drafts: List[Dict[str, Any]] = []
    all_cited: List[str] = []

    def signature(role: str, closing: Optional[str] = None) -> List[Dict[str, str]]:
        out = [{"t": "right", "x": closing}] if closing else []
        out.append({"t": "right", "x": uname or f"Signature of the {role}"})
        out.append({"t": "right", "x": f"Dated: {today_s}"})
        return out

    def facts_for(label: str) -> List[str]:
        return [n.replace("OTHERPARTY", label) for n in narrative] if narrative else _fallback_paragraphs(facts, label)

    def ppc_sections(cited: List[str]) -> Tuple[str, str]:
        cs = [s for s in analysis["sections"] if s["prong"] == "criminal" and s["id"].startswith("PPC-")
              and s["role"] in ("primary", "alternative", "supplementary")]
        cited.extend(s["id"] for s in cs)
        return (_join([s["cite"] for s in cs]) or "the applicable provisions of the Pakistan Penal Code",
                "offence" if len(cs) == 1 else "offences")

    def attachments(heading: str, extra: Optional[str] = None) -> List[Dict[str, str]]:
        items = ([extra] if extra else []) + _enclosures(facts)
        return [{"t": "heading", "x": heading}, {"t": "para", "x": "; ".join(items) + "."}] if items else []

    for item in analysis["draft_plan"]:
        kind, cited = item["kind"], []

        if kind in ("legal_notice", "time_barred_notice"):
            addressee = opp_name or "the Addressee"
            barred = kind == "time_barred_notice"
            subject = (f"Subject: Request for payment and written acknowledgment of {what}" if barred
                       else f"Subject: Notice to complete the agreement or refund the advance of {what}" if prop
                       else f"Subject: Legal notice for recovery of {what}")
            blocks: List[Dict[str, str]] = [
                {"t": "title", "x": "Notice for Settlement and Written Acknowledgment of Debt" if barred else "Legal Notice"},
                {"t": "subtitle", "x": "Request for payment or written acknowledgment" if barred else "Demand within fourteen (14) days of receipt"},
                {"t": "meta", "x": f"Date: {today_s}"},
                {"t": "meta", "x": "Delivery: registered post (A.D.) and courier to the addressee's last known address, with a copy by WhatsApp or email where available"},
                {"t": "meta", "x": f"To: {addressee}"},
                {"t": "meta", "x": f"From: {uname or 'the sender'}"},
                {"t": "meta", "x": subject},
                {"t": "para", "x": "Sir/Madam,"},
            ]
            paras = facts_for(addressee)
            if barred:
                paras.append("I request you to either pay the full amount within fourteen (14) days of receiving this notice, or to sign the acknowledgment printed below confirming the debt and your promise to pay. A signed written promise to pay a debt is enforceable under " + kb.cite("ICA-25") + ".")
                cited.append("ICA-25")
                paras.append("This notice is issued without prejudice to all my rights and remedies under the law.")
            else:
                lp = _legal_paragraph(analysis, kb, None, cited)
                if lp:
                    paras.append(lp)
                if prop:
                    ask = ("You are hereby called upon, within fourteen (14) days of receipt of this notice, to complete the transfer of the property "
                           f"under the agreement upon receipt of the balance consideration, or in the alternative to refund the advance of {what} to me")
                    fail = "to file a suit for specific performance with a temporary injunction before the competent civil court"
                else:
                    ask = f"You are hereby called upon to pay {what} to me within fourteen (14) days of receipt of this notice"
                    fail = ("to initiate civil proceedings for recovery" + (" and to lodge a criminal complaint against you" if analysis["track"] != "civil" else "")
                            + f" before the competent forums at {where}")
                paras.append(f"{ask}, failing which I shall be constrained, entirely at your risk as to costs and consequences, {fail}.")
                paras.append("This notice is issued without prejudice to my other rights and remedies in law.")
            blocks += _numbered(paras)
            blocks += signature("sender", "Yours faithfully,")
            blocks += attachments("Enclosures (copies)")
            if barred:
                blocks += [
                    {"t": "heading", "x": "Acknowledgment of debt and promise to pay"},
                    {"t": "para", "x": f"I, {opp_name or 'the undersigned'}, acknowledge that I owe {uname or 'the creditor'} {what}, and I promise to pay the said amount in full within thirty (30) days of signing this acknowledgment."},
                    {"t": "meta", "x": "Signature: ______________________"},
                    {"t": "meta", "x": f"Name: {opp_name or '______________________'}"},
                    {"t": "meta", "x": "Date: ______________________"},
                ]

        elif kind in ("fir_application", "magistrate_complaint"):
            accused = opp_name or "the Accused"
            secs, noun = ppc_sections(cited)
            fir = kind == "fir_application"
            route = kb.cite("CrPC-154" if fir else "CrPC-200")
            cited.append("CrPC-154" if fir else "CrPC-200")
            blocks = ([{"t": "meta", "x": "To,"}, {"t": "meta", "x": "The Station House Officer,"},
                       {"t": "meta", "x": f"Police Station having territorial jurisdiction, {where}."}] if fir
                      else [{"t": "court", "x": f"In the court of the Judicial Magistrate, {where}"}])
            blocks += [{"t": "meta", "x": f"Date: {today_s}"},
                       {"t": "meta", "x": f"Subject: {'Application for registration of FIR' if fir else 'Complaint'} under {route} against {accused} for the {noun} under {secs}."},
                       {"t": "para", "x": "Respectfully Sheweth:"}]
            paras = facts_for(accused)
            lp = _legal_paragraph(analysis, kb, "criminal", cited)
            if lp:
                paras.append(lp)
            paras.append(f"The above facts disclose cognizable {noun} and require action under {route}." if fir
                         else f"This is a non-cognizable matter and I therefore approach this Court directly under {route}.")
            blocks += _numbered(paras)
            blocks.append({"t": "heading", "x": "Prayer"})
            blocks.append({"t": "para", "x": (f"It is respectfully prayed that an FIR be registered against {accused} under {secs} and that the matter be investigated in accordance with law." if fir
                                              else f"It is respectfully prayed that cognizance be taken, my statement be recorded and {accused} be summoned and tried in accordance with law.")})
            blocks += signature("Applicant", "Yours obediently,") if fir else signature("Complainant")
            blocks += attachments("Documents attached")

        else:  # section_22a_petition
            accused = opp_name or "the Accused"
            secs, noun = ppc_sections(cited)
            cite22 = kb.cite("CrPC-22A")
            cited += ["CrPC-22A", "CrPC-154"]
            blocks = [
                {"t": "court", "x": f"In the court of the Sessions Judge, {where}"},
                {"t": "court", "x": "(Ex-officio Justice of the Peace)"},
                {"t": "title", "x": f"Petition under {cite22}"},
                {"t": "meta", "x": f"{uname}  ...  Petitioner" if uname else "The Petitioner"},
                {"t": "center", "x": "Versus"},
                {"t": "meta", "x": f"1. The Station House Officer, Police Station having jurisdiction, {where}"},
                {"t": "meta", "x": f"2. The District Police Officer / Superintendent of Police, {where}"},
                {"t": "meta", "x": f"3. {accused}  ...  Respondents"},
                {"t": "heading", "x": "Petition for a direction to the SHO to register the FIR"},
                {"t": "para", "x": "Respectfully Sheweth:"},
            ]
            paras = facts_for(accused)
            paras.append(f"I gave my information to Respondent No. 1, but he refused to register an FIR under {kb.cite('CrPC-154')} even though the facts disclose the {noun} under {secs}.")
            lp = _legal_paragraph(analysis, kb, "criminal", cited)
            if lp:
                paras.append(lp)
            paras.append("I have no other adequate and efficacious remedy, and a copy of this petition is being served on Respondent No. 2.")
            blocks += _numbered(paras)
            blocks += [{"t": "heading", "x": "Prayer"},
                       {"t": "para", "x": f"It is respectfully prayed that Respondent No. 1 be directed under {cite22} to register an FIR on my information against {accused} under {secs} and to proceed in accordance with law, and that any other relief the Court considers just be granted."}]
            blocks += signature("Petitioner", "Petitioner" if uname else None)
            blocks += [{"t": "heading", "x": "Affidavit"},
                       {"t": "para", "x": f"I, {uname}, the Petitioner, solemnly affirm and declare that the contents of this petition are true and correct to the best of my knowledge and belief and that nothing has been concealed from this Court." if uname
                        else "I, the Petitioner named above, solemnly affirm and declare that the contents of this petition are true and correct to the best of my knowledge and belief and that nothing has been concealed from this Court."},
                       {"t": "right", "x": "Deponent"}]
            blocks += attachments("Annexures", "Copy of my application to the SHO and proof of dispatch")

        all_cited += cited
        drafts.append(_finish(kind, blocks, cited, item["primary"]))

    return drafts, kb.audit_ids(all_cited)
