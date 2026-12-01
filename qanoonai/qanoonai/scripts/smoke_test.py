"""
Black-box check of a RUNNING QanoonAI server using only the standard library.

    python scripts/smoke_test.py                       # http://localhost:8000
    python scripts/smoke_test.py https://your-app.onrender.com

Exercises /api/health, /api/config, the four one-click demo cases through /api/analyze-case,
the security headers, and the PDF export. Exit code 1 if anything fails.
"""
import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
failures = 0


def call(path, payload=None, timeout=60):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, dict(r.headers), r.read()


def check(name, ok, detail=""):
    global failures
    failures += 0 if ok else 1
    print(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail else ""))


try:
    _, h, body = call("/api/health")
    health = json.loads(body)
    check("health", health.get("status") == "ok", f"kb_entries={health.get('kb_entries')} gemini={health.get('llm_configured')} model={health.get('model')}")
    check("security headers", "Content-Security-Policy" in h and h.get("X-Content-Type-Options") == "nosniff")
    check("api key never exposed", "GEMINI" not in body.decode().upper().replace("LLM_CONFIGURED", ""))
    cfg = json.loads(call("/api/config")[2])
    check("config has 4 samples", len(cfg["samples"]) == 4)
    expect = {"cheque": ("hybrid_civil_and_criminal", False), "fraud": ("criminal", False),
              "property": ("civil", False), "barred": ("civil", True)}
    pdf_source = None
    for s in cfg["samples"]:
        _, h, body = call("/api/analyze-case", {"story": s["story"]})
        r = json.loads(body)
        a = r["analysis"]
        track, barred = expect[s["id"]]
        check(f"sample '{s['id']}'", a["track"] == track and (a["limitation"]["status"] == "expired") == barred and r["citation_audit"]["unverified"] == [],
              f"track={a['track']} limitation={a['limitation']['status']} evidence={a['evidence']['score']}% extractor={r['pipeline']['extraction']['mode']}")
        pdf_source = pdf_source or r["drafts"][0]
    status, h, body = call("/api/export-pdf", {"title": pdf_source["title"], "blocks": [{"t": b["t"], "x": b["x"]} for b in pdf_source["blocks"]]})
    check("pdf export", status == 200 and body[:4] == b"%PDF", f"{len(body)} bytes")
    try:
        call("/api/analyze-case", {"story": "too short"})
        check("short input rejected", False)
    except urllib.error.HTTPError as e:
        check("short input rejected", e.code == 422)
except Exception as exc:  # noqa: BLE001
    failures += 1
    print("FAIL could not complete the smoke test:", type(exc).__name__, exc)
print("\nAll checks passed." if not failures else f"\n{failures} check(s) failed.")
sys.exit(1 if failures else 0)
