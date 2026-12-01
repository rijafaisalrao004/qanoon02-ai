"""
QanoonAI - Grounded statutory RAG.

Every statute reference shown to the user comes from legal_kb.json through this module.
The LLM never supplies a section number: the rule engine picks entry ids, the retriever
returns the stored entry, and a citation guard rejects any generated text that cites law.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

KB_PATH = Path(__file__).with_name("legal_kb.json")
_TOKEN = re.compile(r"[a-z0-9\-]+")
_STOP = {"the", "a", "an", "of", "to", "and", "or", "in", "on", "for", "is", "are", "was", "be", "by", "with",
         "that", "it", "as", "at", "from", "this", "his", "her", "he", "she", "i", "my", "me", "they", "not"}

# Words that signal a statutory claim; used to keep LLM-written narrative free of legal citations.
LAW_CITATION = re.compile(
    r"\b(section|sections|sec\.|article|articles|art\.|order\s+[ivxlc]+|rule\s+\d+|ppc|crpc|cpc|qso|"
    r"qanun|penal code|procedure code|limitation act|contract act|specific relief|peca|u/s|under s\.)\b",
    re.IGNORECASE,
)


def _tokens(text: str) -> List[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP and len(t) > 1]


class KnowledgeBase:
    def __init__(self, path: Path = KB_PATH):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.meta: Dict[str, Any] = data["meta"]
        self.acts: Dict[str, Any] = data["acts"]
        self.entries: List[Dict[str, Any]] = data["entries"]
        self._by_id = {e["id"]: e for e in self.entries}
        self._docs: Dict[str, Counter] = {}
        for e in self.entries:
            blob = " ".join([e["title"], e["summary"], " ".join(e.get("keywords", [])),
                             " ".join(i["text"] for i in e.get("ingredients", []))])
            self._docs[e["id"]] = Counter(_tokens(blob))
        n = max(len(self._docs), 1)
        df: Counter = Counter()
        for c in self._docs.values():
            df.update(c.keys())
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}
        self._avgdl = sum(sum(c.values()) for c in self._docs.values()) / n

    # ---- exact lookup (used by the rule engine) ----
    def get(self, entry_id: str) -> Optional[Dict[str, Any]]:
        return self._by_id.get(entry_id)

    def cite(self, entry_id: str) -> str:
        e = self.get(entry_id)
        return e["cite"] if e else entry_id

    def act_name(self, act: str) -> str:
        return self.acts.get(act, {}).get("name", act)

    def is_core(self, act: str) -> bool:
        return bool(self.acts.get(act, {}).get("core"))

    def reference(self, entry_id: str) -> Optional[Dict[str, Any]]:
        """Compact, UI-ready view of an entry (what the front end shows in pop-outs)."""
        e = self.get(entry_id)
        if not e:
            return None
        return {"id": e["id"], "act": e["act"], "act_name": self.act_name(e["act"]), "cite": e["cite"],
                "section": e["section"], "title": e["title"], "summary": e["summary"],
                "punishment": e.get("punishment"), "principles": e.get("principles", []),
                "procedure": e.get("procedure", []), "ingredients": [i["text"] for i in e.get("ingredients", [])],
                "verify": bool(e.get("verify") or (e.get("classification") or {}).get("verify")), "core": self.is_core(e["act"])}

    # ---- keyword search (BM25) used for the "also consider" suggestions ----
    def search(self, query: str, k: int = 5, exclude: Iterable[str] = ()) -> List[Tuple[Dict[str, Any], float]]:
        q = _tokens(query)
        skip = set(exclude)
        scored: List[Tuple[Dict[str, Any], float]] = []
        for eid, counts in self._docs.items():
            if eid in skip:
                continue
            dl = sum(counts.values()) or 1
            score = 0.0
            for t in q:
                f = counts.get(t, 0)
                if f:
                    score += self._idf.get(t, 0.0) * (f * 2.2) / (f + 1.2 * (0.25 + 0.75 * dl / self._avgdl))
            if score > 0:
                scored.append((self._by_id[eid], round(score, 3)))
        scored.sort(key=lambda x: -x[1])
        return scored[:k]

    # ---- citation guard ----
    def narrative_is_clean(self, text: str) -> bool:
        """LLM-written narrative must carry facts only: no statute references, no placeholders."""
        if LAW_CITATION.search(text):
            return False
        return not re.search(r"[\[\]{}<>]|insert|placeholder|lorem", text, re.IGNORECASE)

    def audit_ids(self, cited_ids: Iterable[str]) -> Dict[str, Any]:
        ids = sorted(set(cited_ids))
        missing = [i for i in ids if i not in self._by_id]
        return {"checked": len(ids), "verified": len(ids) - len(missing), "unverified": missing,
                "cited": [self.cite(i) for i in ids if i not in missing]}


_KB: Optional[KnowledgeBase] = None


def get_kb() -> KnowledgeBase:
    global _KB
    if _KB is None:
        _KB = KnowledgeBase()
    return _KB
