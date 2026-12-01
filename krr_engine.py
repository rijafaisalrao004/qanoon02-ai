"""
QanoonAI - deterministic KRR (Knowledge Representation & Reasoning) rule engine.

Pure, auditable Python: no network, no LLM, no randomness. Input is the normalised fact
dictionary produced by the neural layer; output is a diagnosis in which every decision is
recorded in `trace` with the statutory entry ids that justify it.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, Set, Tuple

from krr_evidence import audit_evidence
from krr_vocab import (CLAIM_TYPES, HIGH_COURTS, POLICE_STATUSES, STATUS_LABELS, TRACK_LABELS, TRACKS, add_years,
                       fmt_date, parse_iso)

APPROACHING_DAYS = 180
CIVIL_CLAIMS = {"bounced_cheque", "loan_recovery", "contract_breach", "property_agreement_breach",
                "criminal_breach_of_trust"}
CRIMINAL_CLAIMS = {"bounced_cheque", "criminal_breach_of_trust", "online_fraud", "cheating", "theft",
                   "criminal_intimidation", "hurt"}

# claim -> [(entry id, role, prong, why)]
RULES: Dict[str, List[Tuple[str, str, str, str]]] = {
    "bounced_cheque": [
        ("PPC-489F", "primary", "criminal", "A cheque issued towards a loan or obligation was dishonoured on presentation."),
        ("CPC-O37", "primary", "civil", "A cheque is a bill of exchange, so recovery can be sought by a summary suit where the defendant needs leave to defend."),
    ],
    "loan_recovery": [
        ("CPC-O7R1", "primary", "civil", "Recovery of a loan is a civil claim by plaint; use the summary route only if you hold a cheque or promissory note."),
    ],
    "contract_breach": [
        ("CPC-O7R1", "primary", "civil", "Breach of contract is enforced by a civil plaint claiming damages or performance."),
    ],
    "property_agreement_breach": [
        ("SRA-12", "primary", "civil", "Specific performance of an agreement to sell immovable property can be enforced by the civil court."),
        ("CPC-O39", "primary", "civil", "A temporary injunction can stop the seller from transferring the property while the suit is pending."),
        ("CPC-16", "procedural", "civil", "A suit about immovable property is filed where the property is situated."),
        ("CPC-O7R1", "procedural", "civil", "The plaint must satisfy Order VII Rule 1."),
    ],
    "online_fraud": [
        ("PPC-420", "primary", "criminal", "Money was obtained by deception through an online representation."),
        ("PECA-14", "supplementary", "criminal", "Electronic fraud is a parallel offence for deception through an information system."),
    ],
    "cheating": [("PPC-420", "primary", "criminal", "Money or property was obtained by deception.")],
    "criminal_breach_of_trust": [
        ("PPC-406", "primary", "criminal", "Money or property entrusted to the accused was dishonestly misappropriated."),
        ("PPC-403", "alternative", "criminal", "If entrustment cannot be proved, dishonest misappropriation may still apply."),
    ],
    "theft": [("PPC-379", "primary", "criminal", "Movable property was dishonestly taken without consent.")],
    "criminal_intimidation": [("PPC-506", "primary", "criminal", "Threats were made to cause alarm or compel an act.")],
    "hurt": [("PPC-337", "primary", "criminal", "Bodily injury was caused.")],
}
ROLE_ORDER = {"primary": 0, "alternative": 1, "supplementary": 2, "procedural": 3, "risk": 4}


class _Trace:
    def __init__(self) -> None:
        self.rows: List[Dict[str, Any]] = []

    def add(self, title: str, status: str, detail: str, authority: Optional[List[str]] = None) -> None:
        self.rows.append({"id": f"R{len(self.rows) + 1:02d}", "title": title, "status": status,
                          "detail": detail, "authority": authority or []})


def _signals(facts: Dict[str, Any], claims: Set[str], status: str) -> Set[str]:
    ev = set(facts["evidence_items"])
    s: Set[str] = set()
    if "bounced_cheque" in claims or ev & {"original_cheque", "cheque_return_memo"}:
        s.add("cheque_issued")
    if "bounced_cheque" in claims or "cheque_return_memo" in ev:
        s.add("cheque_dishonoured")
    if claims & {"loan_recovery", "bounced_cheque", "contract_breach", "property_agreement_breach"}:
        s.add("obligation")
    if ev & {"written_agreement", "agreement_photocopy_only", "promissory_note", "receipt", "bank_transfer_receipt", "bank_statement"}:
        s.add("obligation_proof")
    if ev & {"bank_transfer_receipt", "bank_statement"}:
        s.add("money_trail")
    if claims & {"online_fraud", "cheating"}:
        s.add("deception")
    if "online_fraud" in claims:
        s.add("deception_online")
    if "criminal_breach_of_trust" in claims:
        s.update({"entrustment", "misappropriation"})
    for claim, sig in (("theft", "taking"), ("criminal_intimidation", "threat"), ("hurt", "hurt"),
                       ("property_agreement_breach", "property_claim")):
        if claim in claims:
            s.add(sig)
    if "medico_legal_report" in ev:
        s.add("medical_proof")
    if "promissory_note" in ev:
        s.add("promissory_note")
    if status == "police_refused_fir":
        s.add("police_refused")
    return s


def _classification(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    c = entry.get("classification")
    if not c:
        return None
    mx = entry.get("max_years")
    prohibitory = bool(mx is not None and mx >= 10)
    b = c.get("bailable")
    if b is True:
        pos = "Bailable under the Second Schedule: bail can be claimed as of right."
    elif b is False and not prohibitory:
        pos = "Non-bailable but outside the prohibitory clause of s.497(1) CrPC: bail is the rule and refusal the exception, though not an automatic right."
    elif b is False:
        pos = "Falls within the prohibitory clause of s.497(1) CrPC: bail is hard to obtain."
    else:
        pos = "Depends on the specific limb charged: check the Second Schedule."
    return {"cognizable": c.get("cognizable"), "bailable": b, "triable_by": c.get("triable_by"), "max_years": mx,
            "prohibitory_clause": prohibitory, "bail_position": pos, "verify": bool(c.get("verify")),
            "note": c.get("note")}


def _section(kb, sid: str, role: str, prong: Optional[str], why: str, signals: Set[str]) -> Optional[Dict[str, Any]]:
    e = kb.get(sid)
    if not e:
        return None
    ingredients = [{"id": i["id"], "text": i["text"],
                    "status": "stated" if any(n in signals for n in i["needs_any"]) else "to_prove"}
                   for i in e.get("ingredients", [])]
    return {"id": sid, "act": e["act"], "act_name": kb.act_name(e["act"]), "core": kb.is_core(e["act"]),
            "cite": e["cite"], "section": e["section"], "title": e["title"], "role": role, "prong": prong,
            "why": why, "summary": e["summary"], "punishment": e.get("punishment"), "ingredients": ingredients,
            "principles": e.get("principles", []), "procedure": e.get("procedure", []),
            "classification": _classification(e)}


# ---------------------------------------------------------------- limitation
def _limitation(facts: Dict[str, Any], claims: List[str], today: date, kb) -> Dict[str, Any]:
    if not set(claims) & CIVIL_CLAIMS:
        return {"applicable": False, "status": "not_applicable", "notes": [
            "No civil limitation period applies to lodging an FIR for a cognizable offence, but unexplained delay is scrutinised by courts."],
            "bases": [], "authority": []}
    inc, trx, due = (parse_iso(facts.get(k)) for k in ("incident_date", "transaction_date", "due_date"))
    ev = set(facts["evidence_items"])
    bases: List[Dict[str, Any]] = []

    def add(art: str, label: str, start: Optional[date], years: int, start_desc: str) -> None:
        if start:
            exp = add_years(start, years)
            bases.append({"article": art, "cite": kb.cite(art), "label": label, "start": start.isoformat(),
                          "start_desc": start_desc, "years": years, "expiry": exp.isoformat(),
                          "days_remaining": (exp - today).days})

    if "bounced_cheque" in claims:
        add("LA-ART64A", "Summary suit on the dishonoured cheque (Order XXXVII)", inc or due or trx, 3, "date the cheque was dishonoured (when the debt became payable)")
    if "loan_recovery" in claims:
        add("LA-ART57", "Recovery of the underlying loan (money lent)" if "bounced_cheque" in claims else "Recovery of money lent", trx, 3, "date the loan was made")
        add("LA-ART115", "Recovery of a loan repayable on a fixed date", due, 3, "agreed repayment date")
        if not trx and not due:
            add("LA-ART57", "Recovery of money lent", inc, 3, "date of the dispute")
    if "contract_breach" in claims or "criminal_breach_of_trust" in claims:
        add("LA-ART115", "Breach of contract / recovery of entrusted money", inc or due or trx, 3, "date of breach")
    if "property_agreement_breach" in claims:
        add("LA-ART113", "Specific performance of the agreement to sell", due or inc or trx, 3, "date fixed for performance or refusal")

    if not bases:
        return {"applicable": True, "status": "unknown", "bases": [], "authority": ["LA-3"], "notes": [
            "No usable date was found, so limitation cannot be calculated. Provide the date the money was due or the contract was broken."]}
    op = min(bases, key=lambda b: b["expiry"])  # cautious: the earliest plausible deadline governs the warning
    start, expiry = parse_iso(op["start"]), parse_iso(op["expiry"])
    elapsed = (today - start).days
    remaining = (expiry - today).days
    status = "expired" if remaining < 0 else "approaching" if remaining <= APPROACHING_DAYS else "within"
    notes, lifelines = [], []
    for alt in sorted(bases, key=lambda b: b["expiry"]):
        if alt is not op and alt["expiry"] > op["expiry"] and parse_iso(alt["expiry"]) >= today:
            notes.append(f"A less cautious reading ({alt['label']}, {alt['cite']}) would allow filing until {fmt_date(parse_iso(alt['expiry']))}. Courts apply different articles to similar facts: file before the earliest date and ask a lawyer which applies.")
    if "bounced_cheque" in claims:
        notes.append("Some High Court decisions count the three years from the date written on the cheque (Article 73) instead of the date of dishonour: treat the cheque date as your safest deadline.")
    if (ev & {"written_agreement", "agreement_photocopy_only"}) and op["article"] in ("LA-ART115", "LA-ART57"):
        alt = add_years(start, 6)
        notes.append(f"If the agreement is a registered document, Article 116 allows six years, until {fmt_date(alt)}.")
        if status == "expired" and alt >= today:
            lifelines.append({"id": "LA-ART116", "text": f"A registered written contract may still be in time until {fmt_date(alt)} under Article 116."})
    if status == "expired":
        lifelines += [
            {"id": "LA-19", "text": "A written, signed acknowledgment or a part-payment made before the period ended starts a fresh period."},
            {"id": "ICA-25", "text": "A new signed written promise by the debtor to pay the time-barred debt is enforceable."},
            {"id": "LA-18", "text": "If the debtor's fraud concealed your right to sue, time runs from when you discovered it."},
            {"id": "LA-14", "text": "Time spent in good faith in a court without jurisdiction is excluded."}]
    return {"applicable": True, "status": status, "operative": op, "bases": sorted(bases, key=lambda b: b["expiry"], reverse=True),
            "start_date": op["start"], "expiry_date": op["expiry"], "period_years": op["years"], "limit_days": op["years"] * 365,
            "days_elapsed": elapsed, "days_remaining": remaining,
            "percent_elapsed": max(0, min(100, round(100 * elapsed / (op["years"] * 365)))),
            "notes": notes, "lifelines": lifelines, "authority": [op["article"], "LA-3"] + (["LA-ART73"] if "bounced_cheque" in claims else [])}


# ---------------------------------------------------------------- forums
def _forums(facts: Dict[str, Any], civil: bool, criminal: bool, claims: List[str]) -> Dict[str, Any]:
    city, prov = facts.get("city"), facts.get("province")
    hc = HIGH_COURTS.get(prov or "", None)
    out: Dict[str, Any] = {"city": city, "province": prov, "high_court": hc}
    if civil:
        prop = "property_agreement_breach" in claims
        out["civil"] = {
            "court": f"Civil Judge, {city}" if city else "Civil Judge where the defendant lives or the cause of action arose",
            "basis": ("Court where the property is situated (s.16 CPC); lowest competent grade (s.15)." if prop else
                      "Where the defendant resides or the cause of action arose (s.20 CPC); lowest competent grade (s.15)."),
            "authority": ["CPC-9", "CPC-16" if prop else "CPC-20", "CPC-15"],
            "note": "The Civil Judge's pecuniary limit depends on the provincial civil courts law: confirm the current limit before filing."}
    if criminal:
        out["criminal"] = {
            "police_station": f"Police station with jurisdiction over the place of the offence ({city})" if city else "Police station with jurisdiction over the place of the offence",
            "trial_court": f"Judicial Magistrate (1st class), {city}" if city else "Judicial Magistrate (1st class) of the district",
            "justice_of_peace": f"Sessions Judge, {city} (ex-officio Justice of the Peace)" if city else "Sessions Judge of the district (ex-officio Justice of the Peace)",
            "authority": ["CrPC-154", "CrPC-22A"]}
    return out


# ---------------------------------------------------------------- roadmap
def _stage(sid: str, title: str, text: str, authority: List[str], status: str, optional: bool = False) -> Dict[str, Any]:
    return {"id": sid, "title": title, "text": text, "authority": authority, "status": status, "optional": optional}


def _criminal_lane(facts, claims, status, cognizable: bool) -> List[Dict[str, Any]]:
    order = ["c1", "c2", "c3", "c4", "c5", "c6", "c7"]
    cur = {"not_started": "c1", "legal_notice_sent": "c2", "police_refused_fir": "c3", "fir_registered": "c4"}[status]
    online = "online_fraud" in claims
    c2_title = "Apply to the SHO for an FIR" if cognizable else "Complaint before the Magistrate"
    c2_text = ("Submit a written application at the police station with jurisdiction, ask that the information be recorded, read over and signed, and keep a receiving copy."
               + (" You may also lodge an online complaint with the federal cybercrime agency." if online else "")) if cognizable else \
              "The offence is non-cognizable, so police cannot investigate without a Magistrate's order: file a complaint before the Magistrate (s.200) with your documents and witnesses."
    stages = [
        ("c1", "Preserve and organise evidence", "Secure originals, keep the phone with the chats untouched, obtain bank statements or memos and list witnesses.", ["QSO-73", "QSO-164"], False),
        ("c2", c2_title, c2_text, ["CrPC-154" if cognizable else "CrPC-200"], False),
        ("c3", "If the SHO refuses: petition the Justice of the Peace", "Send the application to the SP/DPO by registered post, then petition the Sessions Judge under ss.22-A/22-B with proof of refusal and an affidavit.", ["CrPC-22A"], status != "police_refused_fir"),
        ("c4", "Investigation and police report (challan)", "Police record statements and collect documents; the final report goes to the Magistrate under s.173. Cooperate and hand over originals for verification.", ["CrPC-173"], False),
        ("c5", "Bail stage (accused applies)", "The accused may seek pre-arrest or post-arrest bail. Be ready to oppose with documents; bail is usually the rule where the maximum sentence is below ten years.", ["CrPC-497", "CrPC-498"], False),
        ("c6", "Cognizance, charge and trial", "The court frames the charge, records prosecution evidence (witnesses and exhibits under the Qanun-e-Shahadat), the accused's statement and defence evidence, then hears arguments.", ["CrPC-242", "QSO-17"], False),
        ("c7", "Judgment and remedies", "Conviction or acquittal, fine or compensation orders, then appeal or revision.", ["CrPC-242"], False),
    ]
    out = []
    for sid, title, text, auth, optional in stages:
        i, c = order.index(sid), order.index(cur)
        stt = "done" if i < c else "current" if i == c else "upcoming"
        out.append(_stage(sid, title, text, auth, stt, optional))
    return out


def _civil_lane(facts, claims, status, lim_status: str) -> List[Dict[str, Any]]:
    prop = "property_agreement_breach" in claims
    summary = "bounced_cheque" in claims or "promissory_note" in facts["evidence_items"]
    if lim_status == "expired":
        return [
            _stage("v1", "Limitation check: claim appears time-barred", "A suit filed now is exposed to dismissal (s.3 Limitation Act) and rejection of the plaint (Order VII Rule 11(d)). Check the lifelines listed in the deadline audit.", ["LA-3", "CPC-O7R11"], "current"),
            _stage("v2", "Seek a written acknowledgment or settlement", "Ask the debtor to sign a fresh written promise to pay or a repayment schedule; a signed written promise is enforceable.", ["ICA-25", "LA-19"], "upcoming"),
            _stage("v3", "File a suit only if a lifeline applies", "Without an acknowledgment, part-payment, fraud or wrong-forum exclusion, filing is likely to fail.", ["CPC-O7R1"], "blocked", True),
        ]
    where = "where the property lies (s.16)" if prop else "where the defendant lives or the cause of action arose (s.20)"
    v3 = (f"File the plaint {where} with the court fee, annexing documents."
          + (" Use the summary procedure on the cheque; the defendant must obtain leave to defend." if summary else "")
          + (" File an injunction application with the plaint to stop transfer of the property." if prop else ""))
    auth3 = ["CPC-9", "CPC-16" if prop else "CPC-20", "CPC-O7R1"] + (["CPC-O37"] if summary else []) + (["CPC-O39", "SRA-12"] if prop else [])
    stages = [
        ("v1", "Check limitation and gather documents", "Confirm the deadline, collect originals and arrange your witnesses.", ["LA-3", "QSO-73"], False),
        ("v2", "Send a 14-day legal notice", "A written demand records refusal and may produce payment; it is advisable but not a precondition for most suits.", ["CPC-O7R1"], False),
        ("v3", "File the plaint", v3, auth3, False),
        ("v4", "Summons and defence", "In a summary suit the defendant applies for leave to defend; in an ordinary suit a written statement is filed (Order VIII)." if summary else "The defendant files a written statement (Order VIII).", ["CPC-O37" if summary else "CPC-TRIAL"], False),
        ("v5", "Issues and evidence", "The court frames issues and records evidence; produce originals, attesting witnesses and electronic records properly.", ["CPC-TRIAL", "QSO-17", "QSO-79", "QSO-164"], False),
        ("v6", "Arguments, judgment and decree", "The court hears arguments and passes a judgment and decree.", ["CPC-TRIAL"], False),
        ("v7", "Execution", "Enforce the decree by attaching bank accounts or property; appeal or revision is available to either side.", ["CPC-TRIAL"], False),
    ]
    cur = "v3" if status == "legal_notice_sent" else "v1"
    ids = [s[0] for s in stages]
    return [_stage(sid, t, x, a, "done" if ids.index(sid) < ids.index(cur) else "current" if sid == cur else "upcoming", o)
            for sid, t, x, a, o in stages]


# ---------------------------------------------------------------- main entry point
def analyze(facts: Dict[str, Any], kb, today: Optional[date] = None) -> Dict[str, Any]:
    today = today or date.today()
    tr = _Trace()
    claims: List[str] = list(facts["claim_types"])
    status = facts["police_or_court_status"] if facts["police_or_court_status"] in POLICE_STATUSES else "not_started"
    warnings: List[str] = list(facts.get("notes", []))

    # R: claim classification and track routing
    civil = bool(set(claims) & CIVIL_CLAIMS)
    criminal = bool(set(claims) & CRIMINAL_CLAIMS)
    hint = facts.get("llm_track")
    if not claims:
        civil, criminal = (hint in ("civil", "hybrid_civil_and_criminal")) or hint is None, hint in ("criminal", "hybrid_civil_and_criminal")
        warnings.append("The account could not be mapped to a specific claim type, so general guidance is shown. Add what was promised, paid or done, and by whom.")
        tr.add("Claim classification", "warn", "No known claim type was identified in the facts.", [])
    else:
        tr.add("Claim classification", "info", "Facts map to: " + ", ".join(CLAIM_TYPES[c] for c in claims) + ".", [])
    track = "hybrid_civil_and_criminal" if civil and criminal else "criminal" if criminal else "civil"
    dual = civil and criminal
    reason = ("a dishonoured cheque gives both a criminal offence and a civil recovery right" if "bounced_cheque" in claims
              else "the same facts disclose a criminal offence and a civil claim" if dual
              else "only a criminal offence is disclosed" if criminal else "only a civil claim is disclosed")
    tr.add("Track router", "pass", f"Engine track: {TRACK_LABELS[track]} ({reason})." + (
        f" The language model suggested '{hint}'; the rule engine's decision prevails." if hint and hint != track else ""),
        ["PPC-489F", "CPC-O37"] if "bounced_cheque" in claims else [])
    if claims and set(claims) <= {"online_fraud", "cheating", "theft", "criminal_intimidation", "hurt"} and facts.get("amount_pkr"):
        tr.add("Optional civil recovery", "info", "A civil suit to recover the money is possible once the accused is identified, but the criminal route is the primary remedy.", [])
    if set(claims) == {"loan_recovery"}:
        tr.add("Criminal route screen", "info", "Non-payment of a loan alone is a civil wrong: cheating needs dishonest intent from the start and a cheque needs to have been dishonoured, so an FIR is not advised on these facts.", ["PPC-420"])

    signals = _signals(facts, set(claims), status)

    # R: section selection
    chosen: Dict[str, Dict[str, Any]] = {}

    def pick(sid: str, role: str, prong: Optional[str], why: str) -> None:
        if sid in chosen:
            if ROLE_ORDER[role] < ROLE_ORDER[chosen[sid]["role"]]:
                chosen[sid]["role"] = role
            return
        sec = _section(kb, sid, role, prong, why, signals)
        if sec:
            chosen[sid] = sec

    for c in claims:
        for sid, role, prong, why in RULES.get(c, []):
            pick(sid, role, prong, why)
    if "promissory_note" in facts["evidence_items"] and "loan_recovery" in claims:
        pick("CPC-O37", "primary", "civil", "A promissory note is a negotiable instrument, so the summary procedure is available.")
    if civil:
        pick("CPC-9", "procedural", "civil", "Civil courts try all suits of a civil nature.")
        if "property_agreement_breach" not in claims:
            pick("CPC-20", "procedural", "civil", "Territorial jurisdiction follows where the defendant resides or the cause of action arose.")
    cog_vals = [chosen[s]["classification"]["cognizable"] for s in chosen if chosen[s]["prong"] == "criminal" and chosen[s]["role"] == "primary" and chosen[s]["classification"]]
    cognizable = (not cog_vals) or any(v in (True, "varies", "see PECA") for v in cog_vals)
    if criminal:
        pick("CrPC-154" if cognizable else "CrPC-200", "procedural", "criminal",
             "Cognizable offences are reported by FIR." if cognizable else "Non-cognizable offences go to the Magistrate by complaint.")
        if status == "police_refused_fir":
            pick("CrPC-22A", "primary", "criminal", "The police refused to register the FIR, so the Justice of the Peace can be petitioned.")
        else:
            pick("CrPC-22A", "procedural", "criminal", "Fallback if the police refuse to register the FIR.")
        for sid, why in (("CrPC-173", "Police report after investigation."), ("CrPC-497", "Bail after arrest."), ("CrPC-498", "Pre-arrest bail."), ("CrPC-242", "Charge and trial.")):
            pick(sid, "procedural", "criminal", why)
        signals.add("cognizable_offence")
        for sec in chosen.values():
            for ing in sec["ingredients"]:
                if ing["id"] == "cognizable" and ing["status"] == "to_prove":
                    ing["status"] = "stated"
    tr.add("Statutory mapping", "pass", f"{len([s for s in chosen.values() if s['role'] == 'primary'])} primary provision(s) selected from the knowledge base: " +
           ", ".join(s["cite"] for s in chosen.values() if s["role"] == "primary") + ".", [s["id"] for s in chosen.values() if s["role"] == "primary"])
    for sec in chosen.values():
        if sec["prong"] == "criminal" and sec["role"] == "primary" and sec["ingredients"]:
            open_ing = [i["text"] for i in sec["ingredients"] if i["status"] == "to_prove"]
            tr.add(f"Ingredient check: {sec['cite']}", "warn" if open_ing else "pass",
                   ("Still to be proved: " + "; ".join(open_ing) + ".") if open_ing else "All statutory ingredients are covered by the facts as stated.", [sec["id"]])

    # R: offence classification
    for sec in chosen.values():
        c = sec["classification"]
        if c and sec["role"] == "primary":
            cg = {True: "cognizable", False: "non-cognizable"}.get(c["cognizable"], "classification varies")
            bl = {True: "bailable", False: "non-bailable"}.get(c["bailable"], "bail depends on the limb")
            tr.add(f"Offence classification: {sec['cite']}", "info", f"{cg.capitalize()}, {bl}; triable by {c['triable_by']}. {c['bail_position']}", [sec["id"]])

    # R: limitation
    lim = _limitation(facts, claims, today, kb)
    if lim["status"] == "expired":
        tr.add("Limitation check", "fail", f"Expired on {fmt_date(parse_iso(lim['expiry_date']))} ({-lim['days_remaining']} days ago) on the most favourable basis: {lim['operative']['label']}.", lim["authority"])
        pick("LA-3", "risk", "civil", "A suit filed after the prescribed period must be dismissed.")
        pick("CPC-O7R11", "risk", "civil", "A plaint that appears time-barred is liable to rejection.")
        warnings.append("The civil claim appears time-barred. Do not file a suit before checking the lifelines in the deadline audit.")
    elif lim["status"] == "approaching":
        tr.add("Limitation check", "warn", f"Only {lim['days_remaining']} days remain (expires {fmt_date(parse_iso(lim['expiry_date']))}): file promptly.", lim["authority"])
        pick("LA-3", "risk", "civil", "A suit filed after the prescribed period must be dismissed.")
    elif lim["status"] == "within":
        tr.add("Limitation check", "pass", f"Within time: {lim['days_elapsed']} days elapsed of {lim['limit_days']}; {lim['days_remaining']} days remain (expires {fmt_date(parse_iso(lim['expiry_date']))}).", lim["authority"])
    elif lim["status"] == "unknown":
        tr.add("Limitation check", "warn", lim["notes"][0], ["LA-3"])
        warnings.append(lim["notes"][0])
    else:
        tr.add("Limitation check", "info", lim["notes"][0], [])
    if lim.get("operative"):
        pick(lim["operative"]["article"], "procedural", "civil", f"Limitation period for: {lim['operative']['label']}.")
    inc = parse_iso(facts.get("incident_date"))
    if criminal and inc and (today - inc).days > 90:
        warnings.append(f"The incident is {(today - inc).days} days old. Courts expect an explanation for delay in reporting: write down why you waited.")

    # R: forum
    forums = _forums(facts, civil, criminal, claims)
    parts = []
    if civil:
        parts.append(f"civil: {forums['civil']['court']}")
    if criminal:
        parts.append(f"criminal: {forums['criminal']['trial_court']}")
    tr.add("Forum and jurisdiction", "pass" if facts.get("city") else "warn", "; ".join(parts) + (f"; appeals to the {forums['high_court']}." if forums.get("high_court") else "."),
           forums.get("civil", {}).get("authority", []) + forums.get("criminal", {}).get("authority", []))
    if not facts.get("city"):
        warnings.append("No city was given, so the forum is described generically.")
    if not facts.get("amount_pkr") and civil:
        warnings.append("No amount was given: court fee and the court's pecuniary grade cannot be worked out.")

    # R: evidence
    evidence = audit_evidence(facts, claims)
    tr.add("Qanun-e-Shahadat evidence audit", "pass" if evidence["score"] >= 80 else "warn" if evidence["score"] >= 40 else "fail",
           f"Readiness {evidence['score']}% ({evidence['grade']}); admissibility {evidence['admissibility']}%, completeness {evidence['completeness'] if evidence['completeness'] is not None else 'n/a'}%." +
           (" " + " ".join(evidence["caps"]) if evidence["caps"] else ""), evidence["authority"])

    # R: roadmap + draft plan
    barred = lim["status"] == "expired"
    roadmap = {}
    if criminal:
        roadmap["criminal"] = _criminal_lane(facts, claims, status, cognizable)
    if civil:
        roadmap["civil"] = _civil_lane(facts, claims, status, lim["status"])
    plan: List[Dict[str, Any]] = []
    if civil and not criminal and barred:
        plan.append({"kind": "time_barred_notice", "primary": True})
    elif civil and status != "legal_notice_sent" and not barred:
        plan.append({"kind": "legal_notice", "primary": not criminal})
    if criminal:
        if status == "police_refused_fir":
            plan.append({"kind": "section_22a_petition", "primary": True})
        elif status != "fir_registered":
            plan.append({"kind": "fir_application" if cognizable else "magistrate_complaint", "primary": True})
    if not claims:
        plan = []  # no grounded diagnosis, so no draft
    tr.add("Procedural stage and drafts", "pass" if claims else "warn", f"Stage: {STATUS_LABELS[status]}. Drafts to generate: " + (", ".join(p["kind"].replace("_", " ") for p in plan) or ("none, because no claim type was identified" if not claims else "none needed at this stage")) + ".", [])

    sections = sorted(chosen.values(), key=lambda s: (ROLE_ORDER[s["role"]], 0 if s["prong"] == "criminal" else 1))
    primaries = [s for s in sections if s["role"] == "primary" and s["prong"]]
    if dual and "bounced_cheque" in claims:
        headline = "Dual remedy: a criminal case under Section 489-F PPC and a civil summary suit under Order XXXVII CPC can run in parallel."
    elif track == "criminal":
        headline = "Criminal track: " + ", ".join(s["cite"] for s in primaries if s["prong"] == "criminal") + "."
    elif track == "civil":
        headline = "Civil track: " + (", ".join(s["cite"] for s in primaries) or "civil suit before the competent court") + "."
    else:
        headline = "Dual remedy: criminal and civil proceedings can run in parallel."
    if barred:
        headline += " The civil claim appears time-barred."

    return {
        "track": track, "track_label": TRACK_LABELS[track], "llm_track_hint": hint, "claim_types": claims,
        "claim_labels": [CLAIM_TYPES[c] for c in claims], "headline": headline, "status": status,
        "status_label": STATUS_LABELS[status],
        "dual_remedy": {"active": dual, "explanation": (
            "Criminal and civil proceedings are independent: filing one does not bar the other, and they can proceed in parallel." if dual else "")},
        "sections": sections, "limitation": lim, "forums": forums, "evidence": evidence, "roadmap": roadmap,
        "draft_plan": plan, "warnings": list(dict.fromkeys(warnings)), "trace": tr.rows, "cognizable": cognizable,
    }
