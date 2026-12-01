"""
QanoonAI - controlled vocabulary and input guard for the symbolic layer.

The neural layer (Gemini or the offline heuristics) must map free text INTO this vocabulary.
Anything outside it is dropped by normalize_facts(), so the rule engine only ever sees
known claim types, evidence tokens and statuses.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

TRACKS = ("criminal", "civil", "hybrid_civil_and_criminal")
TRACK_LABELS = {
    "criminal": "Criminal Track",
    "civil": "Civil Track",
    "hybrid_civil_and_criminal": "Dual Remedy: Civil + Criminal",
}
POLICE_STATUSES = ("not_started", "police_refused_fir", "fir_registered", "legal_notice_sent")
STATUS_LABELS = {
    "not_started": "Nothing filed yet",
    "police_refused_fir": "Police refused to register an FIR",
    "fir_registered": "FIR already registered",
    "legal_notice_sent": "Legal notice already sent",
}

CLAIM_TYPES = {
    "bounced_cheque": "Dishonoured cheque",
    "loan_recovery": "Recovery of loan / money",
    "contract_breach": "Breach of contract",
    "property_agreement_breach": "Breach of agreement to sell property",
    "online_fraud": "Online / digital fraud",
    "cheating": "Cheating / fraud",
    "criminal_breach_of_trust": "Criminal breach of trust",
    "theft": "Theft",
    "criminal_intimidation": "Threats / criminal intimidation",
    "hurt": "Physical hurt / assault",
}

# token -> (label, kind)
EVIDENCE_CATALOG: Dict[str, Tuple[str, str]] = {
    "original_cheque": ("Original dishonoured cheque", "document"),
    "cheque_return_memo": ("Bank cheque-return (dishonour) memo", "document"),
    "written_agreement": ("Signed written agreement / stamp-paper deed", "document"),
    "agreement_photocopy_only": ("Photocopy or scan of the agreement only", "document"),
    "promissory_note": ("Promissory note / written undertaking to pay", "document"),
    "receipt": ("Signed receipt / acknowledgment of debt", "document"),
    "legal_notice_copy": ("Copy of legal notice with postal proof", "document"),
    "attested_by_two_witnesses": ("Document attested by two witnesses", "attestation"),
    "attested_by_one_witness": ("Document attested by one witness", "attestation"),
    "eyewitnesses": ("Eyewitness(es)", "witness"),
    "bank_transfer_receipt": ("Bank / IBFT / Easypaisa / JazzCash transfer receipt", "digital"),
    "bank_statement": ("Bank statement", "digital"),
    "whatsapp_chats": ("WhatsApp / chat messages", "digital"),
    "emails": ("Emails", "digital"),
    "sms": ("SMS messages", "digital"),
    "call_recording": ("Call recording / voice notes", "digital"),
    "cctv_footage": ("CCTV / video footage", "digital"),
    "screenshots": ("Screenshots (profile, advert, payment page)", "digital"),
    "photographs": ("Photographs", "digital"),
    "medico_legal_report": ("Medico-legal certificate / medical report", "expert"),
    "accused_identity_details": ("Accused's identity details (CNIC, phone, account title)", "identity"),
}

_CITIES = {
    "Punjab": ["Lahore", "Faisalabad", "Rawalpindi", "Multan", "Gujranwala", "Sialkot", "Bahawalpur", "Sargodha",
               "Sahiwal", "Gujrat", "Sheikhupura", "Jhang", "Rahim Yar Khan", "Dera Ghazi Khan", "Kasur", "Okara",
               "Mianwali", "Jhelum", "Attock", "Chiniot"],
    "Sindh": ["Karachi", "Hyderabad", "Sukkur", "Larkana", "Mirpur Khas", "Nawabshah", "Jacobabad", "Thatta"],
    "Khyber Pakhtunkhwa": ["Peshawar", "Mardan", "Abbottabad", "Mingora", "Swat", "Kohat", "Bannu",
                           "Dera Ismail Khan", "Nowshera", "Mansehra", "Swabi"],
    "Balochistan": ["Quetta", "Gwadar", "Turbat", "Khuzdar", "Sibi", "Zhob", "Chaman", "Loralai", "Kalat"],
    "Islamabad Capital Territory": ["Islamabad"],
    "Azad Jammu & Kashmir": ["Muzaffarabad", "Kotli"],
    "Gilgit-Baltistan": ["Gilgit", "Skardu"],
}
HIGH_COURTS = {
    "Punjab": "Lahore High Court",
    "Sindh": "High Court of Sindh",
    "Khyber Pakhtunkhwa": "Peshawar High Court",
    "Balochistan": "High Court of Balochistan",
    "Islamabad Capital Territory": "Islamabad High Court",
    "Azad Jammu & Kashmir": "High Court of Azad Jammu & Kashmir",
    "Gilgit-Baltistan": "Gilgit-Baltistan Chief Court",
}
CITY_DB: Dict[str, Tuple[str, str]] = {c.lower(): (c, prov) for prov, cs in _CITIES.items() for c in cs}
CITY_NAMES = sorted(CITY_DB, key=len, reverse=True)

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})


# ---------- date / money helpers ----------
def parse_iso(v: Any) -> Optional[date]:
    if isinstance(v, date):
        return v
    m = re.match(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})", str(v or ""))
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


def fmt_date(d: Optional[date]) -> str:
    return f"{d.day} {calendar.month_name[d.month]} {d.year}" if d else ""


_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _under_1000(n: int) -> str:
    out = []
    if n >= 100:
        out.append(_ONES[n // 100] + " hundred")
        n %= 100
    if n >= 20:
        out.append(_TENS[n // 10] + (("-" + _ONES[n % 10]) if n % 10 else ""))
    elif n > 0 or not out:
        out.append(_ONES[n])
    return " ".join(out)


def amount_words(n: int) -> str:
    if n <= 0:
        return "Zero"
    parts = []
    for size, name in ((10**9, "billion"), (10**6, "million"), (10**3, "thousand")):
        if n >= size:
            parts.append(_under_1000(n // size) + " " + name)
            n %= size
    if n:
        parts.append(_under_1000(n))
    return " ".join(parts).title()


def money(n: Optional[int]) -> str:
    return f"PKR {n:,} (Rupees {amount_words(n)} only)" if n else "the amount in dispute"


# ---------- input guard ----------
def _as_list(v: Any) -> List[Any]:
    return list(v) if isinstance(v, (list, tuple, set)) else ([] if v in (None, "") else [v])


def _clean(v: Any, n: int = 400) -> Optional[str]:
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    s = re.sub(r"[<>\[\]{}]", "", s)
    return s[:n] or None


def fit_sentences(text: str, limit: int = 900) -> str:
    """Trim to whole sentences so a draft never contains a chopped-off sentence."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    out = ""
    for part in re.findall(r"[^.!?]+[.!?]+(?:\s|$)|[^.!?]+$", text):
        if len(out) + len(part) > limit:
            break
        out += part
    out = out.strip()
    return out or text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "..."


def match_city(text: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    if not text:
        return None, None
    low = text.lower()
    for name in CITY_NAMES:
        if re.search(rf"\b{re.escape(name)}\b", low):
            return CITY_DB[name]
    return text.strip().title()[:40], None


def normalize_facts(raw: Dict[str, Any], today: Optional[date] = None) -> Dict[str, Any]:
    """Validate and coerce neural-layer output into the vocabulary the rule engine understands."""
    today = today or date.today()
    notes: List[str] = []

    claims = [c for c in _as_list(raw.get("claim_types")) if isinstance(c, str) and c in CLAIM_TYPES]
    evidence = [e for e in _as_list(raw.get("evidence_items")) if isinstance(e, str) and e in EVIDENCE_CATALOG]
    dropped = [str(x) for x in _as_list(raw.get("evidence_items")) if not (isinstance(x, str) and x in EVIDENCE_CATALOG)]
    if dropped:
        notes.append("Ignored evidence labels outside the controlled vocabulary: " + ", ".join(dropped[:5]))
    if "attested_by_two_witnesses" in evidence and "attested_by_one_witness" in evidence:
        evidence.remove("attested_by_one_witness")

    def dt(key: str) -> Optional[str]:
        d = parse_iso(raw.get(key))
        if d and d > today:
            notes.append(f"{key.replace('_', ' ')} is in the future and was ignored.")
            return None
        return d.isoformat() if d else None

    amount = None
    try:
        a = float(raw.get("amount_pkr")) if raw.get("amount_pkr") not in (None, "") else None
        amount = int(round(a)) if a and 0 < a < 10**12 else None
    except (TypeError, ValueError):
        pass

    city, province = match_city(_clean(raw.get("city"), 60))
    status = raw.get("police_or_court_status")
    track_hint = raw.get("track")
    return {
        "is_legal_dispute": bool(raw.get("is_legal_dispute", True)),
        "llm_track": track_hint if track_hint in TRACKS else None,
        "claim_types": list(dict.fromkeys(claims)),
        "incident_summary": fit_sentences(_clean(raw.get("incident_summary"), 4000) or "", 900),
        "incident_date": dt("incident_date"),
        "transaction_date": dt("transaction_date"),
        "due_date": raw.get("due_date") and parse_iso(raw.get("due_date")) and parse_iso(raw["due_date"]).isoformat() or None,
        "amount_pkr": amount,
        "city": city,
        "province": province,
        "parties": {
            "user_role": _clean(raw.get("user_role"), 40) or "complainant",
            "user_name": _clean(raw.get("user_name"), 60),
            "opposing_party": _clean(raw.get("opposing_party_name"), 60),
        },
        "evidence_items": list(dict.fromkeys(evidence)),
        "police_or_court_status": status if status in POLICE_STATUSES else "not_started",
        "notes": notes,
    }
