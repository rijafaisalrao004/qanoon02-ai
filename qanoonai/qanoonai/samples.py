"""
QanoonAI - the four one-click demo scenarios shown to judges.

Dates are computed relative to today so the legal outcome stays correct whenever the demo
is run: the cheque, fraud and property cases are always inside limitation, and the debt
case is always about four years old (time-barred).
"""
from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Dict, List, Optional


def _ago(today: date, months: int, day: int = 12) -> str:
    m = today.month - months
    y = today.year + (m - 1) // 12
    m = (m - 1) % 12 + 1
    return f"{day} {calendar.month_name[m]} {y}"


def get_samples(today: Optional[date] = None) -> List[Dict[str, Any]]:
    today = today or date.today()
    a = lambda n: _ago(today, n)  # noqa: E731
    return [
        {
            "id": "cheque", "title": "Bounced Cheque & Loan", "subtitle": "Dual PPC 489-F + Order XXXVII CPC",
            "story": (f"My name is Ayesha Siddiqui. My business partner Imran Qureshi took PKR 400,000 from me on {a(14)} on a written stamp paper "
                      "agreement attested by two witnesses, promising to repay within two months. I paid him by bank "
                      f"transfer and I have the receipt. On {a(8)} he gave me a cheque for PKR 400,000, but it bounced "
                      "because of insufficient funds and the bank gave me a return memo. I still have the original "
                      "cheque. On WhatsApp he admitted the debt and kept promising to pay. I live in Lahore."),
        },
        {
            "id": "fraud", "title": "Online Freelance Fraud & Police Refusal", "subtitle": "PPC 420 + CrPC 22-A",
            "story": (f"My name is Bilal Ahmed. On {a(2)} I hired a freelancer named Hamza Tech on Facebook for a web design job and paid "
                      "PKR 85,000 as advance through Easypaisa. After receiving the money he blocked me on WhatsApp and "
                      "his phone is switched off. I have the Easypaisa payment receipt, screenshots of our WhatsApp chat "
                      "and of his Facebook page. I went to the police station in Karachi twice, but the SHO refused to "
                      "register an FIR and said it is a cyber or civil matter."),
        },
        {
            "id": "property", "title": "Property / Contract Breach with WhatsApp Proof", "subtitle": "CPC Sec 9 + QSO Art 164",
            "story": (f"My name is Usman Tariq. In {a(6).split(' ', 1)[1]} I signed an agreement to sell with the seller Asif Mehmood to buy his "
                      "5 marla house in Rawalpindi and paid PKR 1,000,000 as advance by bank transfer. The total price is "
                      "PKR 4,500,000. The agreement has only one witness and I only have a photocopy of it, because he kept "
                      f"the original. He refused to complete the registry on the agreed date, {a(3)}. On WhatsApp he "
                      "admitted taking the advance and promised to transfer the house. I fear he will sell the house to "
                      "someone else."),
        },
        {
            "id": "barred", "title": "Expired 4-Year-Old Debt", "subtitle": "Limitation Act barred case",
            "story": (f"My name is Farhan Qadir. On {a(50)} I lent PKR 600,000 in cash to my neighbour Tariq Mehmood in Islamabad. He signed a "
                      f"receipt on plain paper promising to repay by {a(44)}. He never paid anything and now refuses. "
                      "I never filed any case."),
        },
    ]
