"""
QanoonAI - FastAPI backend.

    GET  /                   single-page UI (static/)
    GET  /api/health         liveness + whether Gemini is configured (never the key)
    GET  /api/config         vocabulary + the four one-click demo cases
    POST /api/analyze-case   Gemini fact extraction + KRR rule engine + statutory RAG + drafts
    POST /api/export-pdf     render a draft to PDF

Security: GEMINI_API_KEY is read from the environment (or a local .env) on the server only. It is never
returned by any endpoint, never logged and never present in front-end code.
"""
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict, defaultdict, deque
from datetime import date
from pathlib import Path
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.exceptions import RequestValidationError  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import extractor  # noqa: E402
from extractor import ExtractionError, llm_configured  # noqa: E402
from pdf_export import build_pdf  # noqa: E402
from pipeline import VERSION, public_config, run_case  # noqa: E402
from retriever import get_kb  # noqa: E402

BASE = Path(__file__).parent
STATIC = BASE / "static"
DEBUG = os.getenv("DEBUG", "false").lower() == "true"
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "false").lower() == "true"
TRUST_PROXY = os.getenv("TRUST_PROXY", "true").lower() == "true"  # Render, Railway and HF Spaces sit behind a proxy

logging.basicConfig(level=logging.DEBUG if DEBUG else logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("qanoonai")

app = FastAPI(title="QanoonAI", version=VERSION,
              docs_url="/docs" if ENABLE_DOCS else None, redoc_url=None, openapi_url="/openapi.json" if ENABLE_DOCS else None)


# ------------------------------------------------------------------ request models
class CaseIn(BaseModel):
    story: str = Field(..., min_length=25, max_length=4000)
    city: Optional[str] = Field(None, max_length=60)
    incident_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    evidence: List[str] = Field(default_factory=list, max_length=30)
    police_status: Optional[str] = Field(None, max_length=30)
    user_name: Optional[str] = Field(None, max_length=60)


class Block(BaseModel):
    t: str = Field("para", max_length=12)
    x: str = Field("", max_length=4000)


class PdfIn(BaseModel):
    title: str = Field("Legal draft", max_length=120)
    blocks: Optional[List[Block]] = Field(None, max_length=200)
    text: Optional[str] = Field(None, max_length=20000)


# ------------------------------------------------------------------ rate limit + cache (in memory)
class RateLimiter:
    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str):
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, int(self.window - (now - q[0])) + 1
            q.append(now)
            if len(self.hits) > 5000:
                for k in [k for k, v in self.hits.items() if not v]:
                    del self.hits[k]
            return True, 0


class TTLCache:
    def __init__(self, ttl: float = 900.0, size: int = 200):
        self.ttl, self.size, self.data, self.lock = ttl, size, OrderedDict(), threading.Lock()

    def get(self, key):
        with self.lock:
            item = self.data.get(key)
            if item and time.monotonic() - item[0] < self.ttl:
                return item[1]
            self.data.pop(key, None)
            return None

    def put(self, key, value):
        with self.lock:
            self.data[key] = (time.monotonic(), value)
            while len(self.data) > self.size:
                self.data.popitem(last=False)


def _int_env(name: str, default: int) -> int:
    try:
        return max(1, int(os.getenv(name, default)))
    except ValueError:
        return default


analyze_limiter = RateLimiter(_int_env("RATE_LIMIT_PER_MIN", 30))
pdf_limiter = RateLimiter(_int_env("RATE_LIMIT_PER_MIN", 30) * 2)
cache = TTLCache()


def _client_ip(request: Request) -> str:
    if TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if fwd:
            return fwd
    return request.client.host if request.client else "unknown"


def _limit(request: Request, limiter: RateLimiter) -> None:
    ok, wait = limiter.check(_client_ip(request))
    if not ok:
        raise HTTPException(status_code=429, detail=f"Too many requests. Please wait {wait} seconds and try again.",
                            headers={"Retry-After": str(wait)})


# ------------------------------------------------------------------ security headers + errors
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; object-src 'none'; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if not (ENABLE_DOCS and (path.startswith("/docs") or path.startswith("/openapi"))):
        response.headers["Content-Security-Policy"] = CSP
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = {str(e.get("loc", ["", ""])[-1]) for e in exc.errors()}
    msg = ("Please describe the dispute in 25 to 4000 characters." if "story" in fields
           else "The request was not valid. Check the date format (YYYY-MM-DD) and the selected options.")
    return JSONResponse(status_code=422, content={"detail": msg})


# ------------------------------------------------------------------ API
@app.get("/api/health")
def health():
    return {"status": "ok", "app": "QanoonAI", "version": VERSION, "kb_entries": len(get_kb().entries),
            "llm_configured": llm_configured(), "model": extractor._models()[0] if llm_configured() else None,
            "today": date.today().isoformat()}


@app.get("/api/config")
def config():
    return public_config()


@app.post("/api/analyze-case")
def analyze_case(payload: CaseIn, request: Request):
    _limit(request, analyze_limiter)
    today = date.today()
    hints = {k: v for k, v in {"city": (payload.city or "").strip() or None, "incident_date": payload.incident_date,
                               "evidence": payload.evidence, "police_status": payload.police_status,
                               "user_name": (payload.user_name or "").strip() or None}.items() if v}
    key = hashlib.sha256(json.dumps([payload.story.strip(), hints, today.isoformat(), llm_configured()],
                                    sort_keys=True).encode()).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return JSONResponse(cached, headers={"X-Cache": "hit"})
    try:
        result = run_case(payload.story.strip(), hints, today)
    except ExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - never leak internals or case text
        log.error("analysis failed: %s", type(exc).__name__, exc_info=DEBUG)
        raise HTTPException(status_code=500, detail="The analysis failed unexpectedly. Please try again.")
    cache.put(key, result)
    return JSONResponse(result, headers={"X-Cache": "miss"})


@app.post("/api/export-pdf")
def export_pdf(payload: PdfIn, request: Request):
    _limit(request, pdf_limiter)
    if not payload.blocks and not (payload.text or "").strip():
        raise HTTPException(status_code=422, detail="Nothing to export.")
    try:
        pdf = build_pdf(payload.title, [b.model_dump() for b in payload.blocks] if payload.blocks else None, payload.text)
    except Exception as exc:  # noqa: BLE001
        log.error("pdf export failed: %s", type(exc).__name__, exc_info=DEBUG)
        raise HTTPException(status_code=500, detail="The PDF could not be created.")
    slug = re.sub(r"[^a-z0-9]+", "-", payload.title.lower()).strip("-")[:60] or "legal-draft"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="qanoonai-{slug}.pdf"'})


# ------------------------------------------------------------------ UI
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=DEBUG)
