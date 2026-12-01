# QanoonAI (WakeelCopilot)

**Neuro-Symbolic Legal Intelligence for Pakistan.** A legal case assistant and court-preparation copilot for ordinary citizens, built for the Global AI Hackathon 2026 (BVDAS with DevNexus).

Describe a dispute in English or Roman Urdu. QanoonAI tells you which Pakistani law applies, whether you are still in time, how strong your evidence is under the Qanun-e-Shahadat Order, the court roadmap for your stage, and gives you a court-ready draft (legal notice, FIR application or a Section 22-A petition) you can copy or download as PDF.

Covers **PPC • CrPC • CPC • Qanun-e-Shahadat** plus the Limitation Act, on both the civil and the criminal track.

> **Legal information, not legal advice.** QanoonAI does not replace a licensed Advocate. See [Accuracy notes](#accuracy-notes) before relying on any output.

## Try it in 10 seconds

Open the live link and click one of the four demo cases:

| Demo case | What it shows |
|---|---|
| Bounced Cheque & Loan | Dual remedy: PPC 489-F (criminal) and Order XXXVII CPC (civil summary suit) in parallel |
| Online Freelance Fraud & Police Refusal | PPC 420 and, because the SHO refused, a petition under CrPC 22-A |
| Property / Contract Breach with WhatsApp Proof | CPC Sec 9, specific performance and injunction; photocopy and single-witness evidence warnings (QSO Arts. 17, 74, 164) |
| Expired 4-Year-Old Debt | Limitation Act bar, plus the lifelines that can still save the claim |

The demo dates are computed relative to today, so each case always behaves the same way.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # then paste your GEMINI_API_KEY (optional, see below)
uvicorn main:app --reload
```

Open <http://localhost:8000>. Without a key the app still works: a built-in offline extractor reads the story and the UI says so. With a key, Gemini reads the story and can write the factual paragraphs of the drafts.

Check a running server end to end (health, four demo cases, security headers, PDF export):

```bash
python scripts/smoke_test.py http://localhost:8000
```

Offline unit tests (no network, no key, no web framework needed):

```bash
python tests/test_pipeline.py        # or: pip install -r requirements-dev.txt && pytest -q
```

## Deploy to a live public link

The app is one FastAPI service that also serves the front end, so a single process is the whole deployment.

**Render.** Push this repo to GitHub, choose *New > Blueprint* (it reads `render.yaml`), then add `GEMINI_API_KEY` under *Environment*. Health check: `/api/health`.
Manual setup: build `pip install -r requirements.txt`, start `uvicorn main:app --host 0.0.0.0 --port $PORT`.

**Railway.** *New Project > Deploy from GitHub*. The `Procfile` is picked up automatically. Add `GEMINI_API_KEY` under *Variables*.

**Hugging Face Spaces (Docker).** Create a Docker Space, push this repo and add this header to the top of `README.md` in the Space:

```yaml
---
title: QanoonAI
sdk: docker
app_port: 7860
---
```

Add `GEMINI_API_KEY` as a Space *secret*.

Free tiers sleep when idle: open the link once before judging so the first request is not a cold start.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | empty | Server-side only. Empty means offline extractor and template drafting. |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary model. Model names change: check the [model list](https://ai.google.dev/gemini-api/docs/models). |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite` | Comma-separated models tried if the primary fails (quota, retired name). |
| `LLM_DRAFTING` | `true` | Let Gemini write the factual paragraphs of drafts. Statute citations are always added by the rule engine. |
| `RATE_LIMIT_PER_MIN` | `30` | Requests per minute per IP for `/api/analyze-case`. |
| `TRUST_PROXY` | `true` | Read the client IP from `X-Forwarded-For` (set on Render, Railway, HF). |
| `ENABLE_DOCS` | `false` | Swagger UI at `/docs`. |
| `DEBUG` | `false` | Verbose logs and reload. |

## How it works

```
 plain English / Roman Urdu
          |
          v
 1. NEURAL   extractor.py     Gemini structured JSON  ->  facts in a controlled vocabulary
          |                   (offline heuristics if no key / quota / error)
          v   krr_vocab.py    input guard: unknown labels dropped, dates and amounts validated
 2. SYMBOLIC krr_engine.py    deterministic rules, every decision written to a rule trace
          |  krr_evidence.py  Qanun-e-Shahadat evidence audit and 0-100 readiness score
          v
 3. GROUNDED retriever.py     statute text, ingredients and principles come only from legal_kb.json
          |
          v
 4. DRAFTS   drafting.py      court-ready documents; pdf_export.py renders the PDF
```

The model never chooses a statute. It only turns words into facts. The rule engine decides the track, sections, deadlines and evidence gaps; the retriever supplies the stored text; and a citation guard rejects any LLM-written paragraph that mentions a section, article or placeholder. Every statute cited in a draft is checked against the knowledge base (`citation_audit` in the response).

What the rule engine decides:

- **Track and dual remedy:** civil, criminal, or both (a dishonoured cheque gives PPC 489-F and Order XXXVII CPC).
- **Sections and ingredients:** which statutory ingredients your facts already cover and which you must still prove.
- **Offence classification:** cognizable or not, bailable or not, prohibitory clause, trial court.
- **Limitation:** takes the *earliest* plausible deadline, flags approaching (180 days) and expired claims, and lists lifelines (acknowledgment, part-payment, fraud, wrong forum).
- **Evidence:** Arts. 17 and 79 (attestation), 72 to 77 (primary and secondary documents), 164 (modern devices), with caps when critical proof is missing.
- **Roadmap and drafts:** the stage you are at, and the right document for it.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, knowledge-base size, whether Gemini is configured (never the key) |
| GET | `/api/config` | Controlled vocabulary and the four demo cases |
| POST | `/api/analyze-case` | `{story, city?, incident_date?, evidence?, police_status?, user_name?}` returns facts, diagnosis, rule trace, evidence audit, roadmap, drafts and statute references |
| POST | `/api/export-pdf` | `{title, blocks}` returns a PDF |

## Hackathon requirements

| Requirement | Where |
|---|---|
| Everyday utility | Plain-language intake; diagnosis, deadlines, evidence audit and drafts in one flow |
| Zero-friction usability | Four one-click demo cases; no sign-up; works without any key |
| AI as a real tool | Gemini extraction and drafting plus a deterministic rule engine and grounded retrieval (not a chatbot wrapper) |
| Security | Key only in server environment (`.env.example`, `.gitignore`); never in the front end; strict CSP; rate limiting; input limits; escaped rendering |
| Branding and polish | Header with logo, code badge and tagline; four result cards; rubber-stamp verdict; disclaimer footer |
| Deployment | `render.yaml`, `Procfile`, `Dockerfile`; single command start |

## Security notes

- `GEMINI_API_KEY` is read with `os.environ` on the server. No endpoint returns it, nothing logs it, and the front end is plain static files.
- Strict Content-Security-Policy (no inline scripts or styles), `nosniff`, `frame-ancestors 'none'`, no-referrer.
- Per-IP rate limit, request-size limits, validated inputs, generic error messages (case text is never logged).
- Your account is not stored. Results are held in memory for 15 minutes, keyed by a hash, so repeated demo clicks do not spend quota. With Gemini enabled, the submitted text is sent to the Gemini API.

## Accuracy notes

This is a hackathon prototype. Please read this before trusting it.

- `legal_kb.json` holds **paraphrased summaries**, ingredients and principles for 45 provisions, not verbatim gazette text. Entries marked `verify` (offence classification, several Limitation Act articles, PECA, the Specific Relief Act) are flagged in the UI and should be checked against the official text and the latest amendments before real use.
- **Qanun-e-Shahadat numbering:** Art. 72 is the general rule (contents proved by primary or secondary evidence), Art. 73 defines primary evidence and Art. 74 secondary evidence, Arts. 75 to 77 say when copies may be used. Some summaries label primary and secondary evidence as Arts. 72 and 73; the statute text uses 73 and 74.
- **Limitation for cheques:** summary suits under Order XXXVII are governed by Art. 64-A (three years from when the debt becomes payable, usually the dishonour date), but some decisions count from the cheque date under Art. 73, so the app tells you to treat the cheque date as the safest deadline. For loans it shows the earliest plausible deadline and the less cautious alternative.
- PECA offences (online fraud) are shown as a parallel route to the federal cybercrime agency and are deliberately not cited in SHO or Section 22-A drafts.
- Urdu script is read only when Gemini is configured; the offline extractor handles English and Roman Urdu.

## Project structure

```
main.py             FastAPI app: API, security headers, rate limit, static UI
pipeline.py         extract -> reason -> retrieve -> draft, as one framework-free function
extractor.py        Gemini structured extraction + offline fallback + citation-guarded drafting text
krr_vocab.py        controlled vocabulary, input guard, date and money helpers
krr_engine.py       deterministic rule engine and rule trace
krr_evidence.py     Qanun-e-Shahadat evidence audit and scoring
retriever.py        grounded statute retrieval and citation audit
drafting.py         legal notice, FIR application, Section 22-A petition, settlement notice
pdf_export.py       PDF rendering (reportlab)
samples.py          the four demo cases
legal_kb.json       statutory knowledge base
static/             index.html, styles.css, app.js
tests/              offline test-suite
scripts/            smoke_test.py for a running server
```

## Extending the knowledge base

Add an object to `legal_kb.json` (`id`, `act`, `cite`, `title`, `summary`, `ingredients`, `principles`, `keywords`, `related`), then reference its id from `RULES` in `krr_engine.py`. The retriever, citation audit and UI pick it up automatically.
