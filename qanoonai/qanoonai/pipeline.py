"""
QanoonAI - the full neuro-symbolic pipeline as one framework-free function.

    story --extract()--> facts --analyze()--> diagnosis --build_drafts()--> court-ready drafts
              (neural)            (symbolic KRR + RAG)          (grounded, citation-audited)

main.py only adds HTTP concerns (validation, rate limits, headers) around run_case().
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional, Set

from drafting import build_drafts
from extractor import draft_narrative, extract
from krr_engine import analyze
from krr_vocab import CITY_DB, EVIDENCE_CATALOG, STATUS_LABELS
from retriever import KnowledgeBase, get_kb
from samples import get_samples

VERSION = "1.0.0"
DISCLAIMER = ("QanoonAI provides legal information and drafting assistance under Pakistani statutes. It does not "
              "replace a licensed Advocate. Laws are amended and courts interpret them case by case: have a lawyer "
              "review every draft before you file or send it.")


def _collect_ids(node: Any, kb: KnowledgeBase, out: Set[str]) -> None:
    """Every statute entry id mentioned anywhere in the analysis (used to ship exact KB text to the UI)."""
    if isinstance(node, str):
        if kb.get(node):
            out.add(node)
    elif isinstance(node, dict):
        for v in node.values():
            _collect_ids(v, kb, out)
    elif isinstance(node, (list, tuple)):
        for v in node:
            _collect_ids(v, kb, out)


def run_case(story: str, hints: Optional[Dict[str, Any]] = None, today: Optional[date] = None) -> Dict[str, Any]:
    today = today or date.today()
    kb = get_kb()

    facts, extraction_meta = extract(story, hints, today)          # neural (or offline heuristics)
    analysis = analyze(facts, kb, today)                           # deterministic KRR rule engine

    narrative, drafting_meta = None, {"mode": "template", "reason": "no_draft_needed"}
    if analysis["draft_plan"]:
        narrative, drafting_meta = draft_narrative(facts, story, kb)
    drafts, audit = build_drafts(facts, analysis, kb, narrative, today)

    ids: Set[str] = set()
    _collect_ids(analysis, kb, ids)
    for d in drafts:
        ids.update(i for i in d["cited"] if kb.get(i))
    refs = {i: kb.reference(i) for i in sorted(ids)}

    return {
        "ok": True,
        "generated_on": today.isoformat(),
        "facts": facts,
        "analysis": analysis,
        "drafts": drafts,
        "refs": refs,
        "citation_audit": audit,
        "pipeline": {"extraction": extraction_meta, "drafting": drafting_meta,
                     "rules_evaluated": len(analysis["trace"])},
        "kb": {"entries": len(kb.entries), "version": kb.meta["version"]},
        "disclaimer": DISCLAIMER,
    }


def public_config(today: Optional[date] = None) -> Dict[str, Any]:
    """Vocabulary and demo cases for the UI, so the front end never duplicates server-side lists."""
    return {
        "version": VERSION,
        "evidence": [{"id": k, "label": v[0], "kind": v[1]} for k, v in EVIDENCE_CATALOG.items()],
        "statuses": [{"id": k, "label": v} for k, v in STATUS_LABELS.items()],
        "cities": sorted({v[0] for v in CITY_DB.values()}),
        "samples": get_samples(today),
        "disclaimer": DISCLAIMER,
    }
