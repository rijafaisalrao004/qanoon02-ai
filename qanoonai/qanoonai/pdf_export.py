"""QanoonAI - render a legal draft (list of typed blocks or plain text) to a clean A4 PDF."""
from __future__ import annotations

import io
import re
from typing import Dict, List, Optional
from xml.sax.saxutils import escape

_MAP = {"\u2014": "-", "\u2013": "-", "\u2192": "->", "\u2022": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"',
        "\u201d": '"', "\u2026": "...", "\u00a0": " ", "\u2265": ">=", "\u2264": "<="}


def _safe(text: str) -> str:
    """Standard PDF fonts cover Latin-1 only; map or drop everything else instead of printing boxes."""
    out = []
    for ch in text:
        ch = _MAP.get(ch, ch)
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append("?")
    return "".join(out)


def _blocks_from_text(text: str) -> List[Dict[str, str]]:
    return [{"t": "para", "x": p.strip()} for p in re.split(r"\n\s*\n", text) if p.strip()]


def build_pdf(title: str, blocks: Optional[List[Dict[str, str]]] = None, text: Optional[str] = None) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    blocks = blocks or _blocks_from_text(text or "")
    base = dict(fontName="Times-Roman", fontSize=11.5, leading=16, textColor=HexColor("#111111"))
    st = {
        "para": ParagraphStyle("para", alignment=TA_JUSTIFY, spaceAfter=7, **base),
        "meta": ParagraphStyle("meta", alignment=TA_LEFT, spaceAfter=2, **base),
        "court": ParagraphStyle("court", alignment=TA_CENTER, spaceAfter=4, **{**base, "fontName": "Times-Bold", "fontSize": 12.5}),
        "title": ParagraphStyle("title", alignment=TA_CENTER, spaceBefore=6, spaceAfter=4, **{**base, "fontName": "Times-Bold", "fontSize": 15, "leading": 19}),
        "subtitle": ParagraphStyle("subtitle", alignment=TA_CENTER, spaceAfter=12, **{**base, "fontName": "Times-Italic"}),
        "center": ParagraphStyle("center", alignment=TA_CENTER, spaceAfter=6, **{**base, "fontName": "Times-Bold"}),
        "heading": ParagraphStyle("heading", alignment=TA_LEFT, spaceBefore=10, spaceAfter=4, **{**base, "fontName": "Times-Bold"}),
        "right": ParagraphStyle("right", alignment=TA_RIGHT, spaceAfter=2, **base),
        "note": ParagraphStyle("note", alignment=TA_LEFT, spaceBefore=4, **{**base, "fontName": "Times-Italic", "fontSize": 9, "leading": 12, "textColor": HexColor("#555555")}),
    }
    flow: list = []
    for b in blocks[:200]:
        t, x = b.get("t", "para"), _safe(str(b.get("x", "")))[:4000]
        if t == "rule":
            flow += [Spacer(1, 6), HRFlowable(width="100%", thickness=0.6, color=HexColor("#999999")), Spacer(1, 4)]
            continue
        if t not in st:
            t = "para"
        if t in ("court", "title"):
            x = x.upper()
        flow.append(Paragraph(escape(x), st[t]))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(HexColor("#666666"))
        canvas.drawCentredString(A4[0] / 2, 11 * mm, f"QanoonAI draft | page {doc.page} | legal information tool: review with a licensed Advocate before use")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=24 * mm, rightMargin=24 * mm, topMargin=22 * mm,
                            bottomMargin=22 * mm, title=_safe(title)[:120], author="QanoonAI")
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
