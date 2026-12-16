# Relay

### The enquiry workspace for independent teams.

For a free HTTPS demo with a private workspace and a separate Postgres database, use [the hosting guide](docs/HOSTING.md) and `render.yaml`. The free database expires after 30 days. `python run_hosted.py` adds sign-in and serves the voice receiver on the same instance. The original `run.py` remains local-only with SQLite.

Live demo: **https://relay-workspace-ttxe.onrender.com**. See [access instructions and verified deployment status](docs/FREE-DEPLOYMENT.md).

Relay turns a small digital agency’s unstructured enquiries into grounded facts, an explained priority, and a reply a person can review. Version 4 adds a phone desk with a Vapi integration, authenticated call reports, customer-only evidence and explicitly approved outbound calls. It retains intelligence, typo-tolerant search, reviewed identity links, transactional workflows, versioned policies, task sequences, CSV intake, audit history and light/dark themes.

**The problem:** enquiries arrive as inconsistent messages. Important details are missing, follow-up takes time, and promising conversations get lost in the noise.

**The outcome:** paste an enquiry or review a phone report, see what is known and missing, understand its score, correct the facts, and prepare an approved reply. Relay does not send email or WhatsApp. Real phone calls are a separate, explicitly approved provider operation.

## Version 4: phone conversations

- **Phone desk:** a persistent call journal, attributed transcript, quoted facts, fit score, end reason, provider cost and human-reviewed CRM intake. Agent questions never become customer facts. Demo reports are visibly fictional and saved as `Phone demo`.
- **Complete voice intake:** the agent asks for name and one email/phone, confirms the contact, then fills the project brief. Complete confirmed calls auto-save as New enquiries; incomplete calls remain for review. Spoken contact formats keep their original customer quotations. See [contact intake and verification](docs/VOICE-CONTACT-INTAKE.md).
- **Saved-agent browser test:** open `/voice-test` to speak directly to the verified saved assistant. Short-lived public credentials restrict the browser to that assistant and prevent prompt overrides. No microphone or call starts on page load. See [the dashboard override fix and test results](docs/SAVED-AGENT-TEST.md).
- **Vapi integration:** inbound report receiver and manual outbound calls through a saved assistant. Downloadable assistant playbook asks permission, gathers the brief and hands it to a human. Voice/transcriber choice is configured in the provider dashboard.
- **Explicit dialing:** provider configuration, an authorized number allowlist, authorization note, expiring preparation, exact-number approval, single-use claim, 10-attempt UTC daily limit and per-number cooldown. There is no automated dialing loop.
- **Failure handling:** authenticated, bounded webhooks; duplicate reports and concurrent approvals are idempotent. Uncertain provider outcomes never trigger retries. Known calls can be reconciled through a provider GET. Oversized or unattributed transcripts cannot silently become partial enquiries.
- **Separate receiver:** only port 8002 is intended for HTTPS webhook exposure. The unauthenticated operator workspace stays on loopback port 8000. The two services share one local database.

Open `http://127.0.0.1:8000/#voice`. Use **Load demo report** for a local walkthrough with no provider request or audio. For real calls, follow [the phone setup guide](docs/VOICE_SETUP.md). Telephony, speech quality and provider configuration still require a real acceptance test; this release was verified with mocked APIs and webhook fixtures. See [v4 verification](docs/VERIFICATION-V4.md).

The browser voice integration has since received a real call report and completed reviewed enquiry intake. A suffix-currency regression (`30,000 INR`) was fixed and verified through the live save/reload/duplicate flow. See [the budget extraction fix](docs/BUDGET-EXTRACTION-FIX.md). Carrier-based phone calling remains untested.

![Relay phone desk](docs/screenshots/v4/phone-review.png)

![Relay intelligence desk](docs/screenshots/v3/intelligence.png)

## Version 3: the growth operations layer

- **Intelligence:** inspect a ranked work queue with separate fit, follow-up urgency, waiting time, freshness, and review contributions. It prioritises work; it does not predict conversion.
- **Search:** BM25 text retrieval, bounded typo matching, trigram identity similarity, and exact email/phone/record lookups. Combine text with `stage:`, `owner:`, `service:`, `source:`, `priority:`, `min:`, and `due:overdue`. Text terms use relevance ranking; filters are combined with AND. Quote multi-word values, e.g. `service:"AI assistant"`.
- **Contact quality:** candidate blocking, normalised contacts, and Jaro–Winkler comparisons surface likely relationships and conflicting identifiers. Link or mark distinct; neither action merges or deletes source messages. Reviewed links appear in record drawers.
- **Automations:** create condition/action workflows. Save a revision, preview the exact before/after changes, and apply the snapshot. Workflow edits, stale record versions, blocked tags, or expired previews reject the run. Replaying a successful preview token returns the original receipt without applying twice.
- **Playbook:** adjust scoring weights, thresholds, and service minimums; preview impact, then publish a revision. New processing uses that policy. Existing scores change only through a separate, version-checked recompute action; source, stage, reply, and approval are preserved.
- **Sequences:** create up to eight manual tasks with delays, enrol records once per template, complete due tasks, pause, resume, or stop. Each enrolment snapshots its steps and persists its state. No email, call, or message is sent.
- **API explorer:** `/docs` is self-hosted and uses the live OpenAPI schema. It can execute explicit same-origin requests without CDN assets or relaxed script policies.

See [the company/technology benchmark](docs/BENCHMARK-AND-ALGORITHMS.md), [the v3 demo](docs/DEMO-V3.md), and [verification](docs/VERIFICATION-V3.md).

## Run in two minutes

Requires Python 3.11 or newer. Run commands inside this `relay` folder.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python run.py
```

On macOS/Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.

Open **http://127.0.0.1:8000**, then select **Explore demo workspace**. Eight fictional enquiries cover complete leads, missing information, budget mismatch, budget ranges, and an AI outage. Loading the demo again does not create duplicates. No API key, JavaScript build, external font, or database server is required.

The sample workspace also includes fictional owners, stages, notes, and follow-up dates. Existing records are never rewritten when the demo is loaded again. Start from Overview, or use the sidebar to open the inbox. Keyboard shortcuts: **Ctrl/Cmd+K** for search, **N** for capture, **/** to focus inbox search, and **G then O/I/P/F** for navigation. Filter selections and colour theme persist in your browser. Record links can be copied and reopened directly.

The database is created at `data/relay.db`, relative to the project, even if started from another working directory. Stop the terminal with Ctrl+C. `RELAY_DB` can select an alternative database path.

## What works

- Preview CSV imports row by row; identify invalid rows and duplicates before committing. The server revalidates at commit and inserts the valid batch in one SQLite transaction. Limit: 100 rows / 1 MB; required column: `text`; optional: `source`.
- Assign a record to Me, Design, or Engineering; schedule timezone-aware follow-ups; add tags and a next step. Complete follow-ups from the dedicated task view.
- Select records to update stage and owner atomically. Undo uses the resulting versions and refuses to overwrite intervening changes. Drag pipeline cards between stages.
- Add internal notes to the audit timeline. Related enquiries from the same email or phone appear in the record drawer.
- Inspect heuristic risk flags for negation, multiple services, below-minimum budgets, instruction-like text, missing facts, and fallback extraction. Suggested next actions consider those flags and follow-up dates.
- Run a fixed 14-case extraction benchmark without touching workspace data or calling an AI provider. Two deliberately visible known gaps are exact calendar dates and written-out amounts; this is a regression dataset, not a claim of production accuracy.
- Highlight source quotations, preserve unsaved reply text while editing properties, search via a keyboard command menu, and use all seven views on mobile.

- Capture manually pasted website or email enquiries; all source labels are manual.
- Extract name, company, email, Indian phone number, service, explicit budget, and relative timeline, with supporting quotes.
- Prioritise using readable, versioned business rules; show missing information and the score breakdown.
- Correct facts using exact source evidence; recalculate the score and regenerate the follow-up.
- Edit, save, copy, and approve replies. Saving new wording invalidates earlier approval.
- Move leads through New → Reviewing → Qualified → Archived using the stage selector.
- Search, filter, sort, export CSV, and view counts and indicated budgets calculated from saved records.
- Preserve the original message on AI failure, display fallback status, and retry the same lead.
- Inspect an audit trail. Events commit in the same SQLite transaction as their changes.
- Prevent stale tabs from overwriting newer changes using a record version.
- Deduplicate case and whitespace variants using a unique SHA-256 fingerprint, including simultaneous submissions.

## Architecture

```mermaid
flowchart LR
    UI[Browser: HTML / CSS / JavaScript] --> API[FastAPI]
    API --> EX[Local extraction or optional OpenAI]
    EX --> G[Schema and evidence validation]
    G --> RULES[Deterministic scoring + reply template]
    RULES --> DB[(SQLite: leads + audit events)]
    DB --> REVIEW[Human review, correction, approval]
    REVIEW --> API
```

`relay/engine.py` owns extraction, evidence validation, budget normalisation, scoring, and reply generation. `relay/intelligence.py` derives review signals. `retrieval.py` and `resolution.py` implement search, work ordering, and contact comparison. `policies.py` validates policy drafts. `enterprise_store.py` owns policy revisions, workflow snapshots/receipts, identity decisions, and sequence state; `enterprise_api.py` exposes their typed routes. `store.py` owns the base lead transactions and audit history. `imports.py` validates CSVs and `evaluation.py` holds the small regression dataset. `app.py` composes the application.

`static/enterprise.html` loads the shared `workspace.js` shell and the `enterprise.js` feature views through a view registry. Both use shared design tokens. Earlier UI entry points remain at `/v2` and `/legacy`. `/openapi.json` is the machine-readable API schema; `/docs` is its local explorer.

### Why these choices

**AI extracts; rules decide.** A language model can help with varied messages, but an auditable ruleset determines priority. A model does not decide who gets a sales response or invent an offer. Drafts are generated from templates, keeping questions tied to missing facts.

**Evidence before confidence scores.** Every non-null field has an exact source quotation. AI outputs must pass schema and quotation checks. This improves traceability but does not prove semantic correctness: a real quote can still be interpreted incorrectly. Human correction is part of the workflow.

**Local-first and runnable without credentials.** The default parser is intentionally conservative. AI calls are optional, have a bounded timeout, and fall back to rules. SQLite keeps setup small and supports atomic writes without a separate service.

**Idempotent capture, explicit retries.** A failed provider call cannot lose the raw enquiry. Retrying updates the existing record and invalidates approval. Qualified and archived records must be moved to Reviewing before reprocessing. A retry replaces earlier fact and draft edits, as stated in the UI.

### Scoring: `agency-v1`

| Signal | Points |
| --- | ---: |
| Recognised service | 30 |
| Recognised INR budget meets the indicative minimum | 30 |
| Recognised INR budget below minimum | 10 |
| Email or Indian phone number | 20 |
| Relative timeline provided | 20 |

High: at least 80 points and a budget meeting the indicative service minimum. Medium: at least 50 points without meeting the High criteria. Low: below 50. A lead below the budget minimum cannot be High priority even if other signals bring its score to 80. These are heuristic labels, not probabilities. Missing core details or fallback processing flag the record for review independently of its priority.

The initial minimums are ₹40,000 for ecommerce, ₹25,000 for automation, ₹20,000 for websites, ₹30,000 for AI assistants, and ₹15,000 for SEO. They describe a fictional agency policy, not market estimates. Use **Playbook** to preview and publish changes. Existing records retain their saved scores until explicitly recomputed or reprocessed. `DEFAULT_POLICY` supplies the initial revision for a new database.

## Optional AI mode

Set variables in the server shell **before** starting the app:

```powershell
$env:OPENAI_API_KEY="your-key"
$env:OPENAI_MODEL="gpt-4.1-mini"
.venv\Scripts\python run.py
```

`.env.example` documents these values. Relay does not automatically load `.env` files. Select **AI + rules** in the capture dialog or retry menu. The key stays server-side. This mode sends the message to OpenAI’s API and may incur API charges. Without a key, the full demo works in local mode. AI outputs use a strict JSON schema; unverifiable responses produce a visible fallback instead of silently accepting them. Error messages do not expose provider payloads or secrets.

Live provider availability and quality require a real key. The included automated AI tests mock HTTP responses and failures; they do not claim a paid live integration was exercised.

## Verification

```powershell
.venv\Scripts\python -m pytest -q
```

Tests cover scoring, evidence, Indian budget ranges, missing details, concurrency, duplicate capture, fallback and retry, mocked AI HTTP calls, fact corrections, approval resets, stale edits, persistence across restarts, CSV formula neutralisation, request validation, and origin/host restrictions.

Optional browser checks use Playwright and launch a separate server on port 8001 with an isolated database:

```powershell
npm install
npx playwright install chromium
npm run test:browser
```

Version 3 screenshots, its browser report, and the backend JUnit report are in `docs/screenshots/v3/`. A separate foundation report under `v3/foundation/` covers the original workflows against the new UI. Tests use isolated local databases under ignored `data/`. `CHROMIUM_PATH` can select an existing Chrome or Chromium executable. The test-client packages are pinned explicitly, including Starlette and HTTPX2.

For the foundation browser suite against v3, set `RELAY_PREVIEW_PATH=/next` and optionally `RELAY_SCREENSHOT_DIR=docs/screenshots/v3/foundation`, then run `npm run test:regression`. Run `npm run benchmark` for the deterministic local capacity smoke test. It does not measure production accuracy or compare Relay’s speed against vendor products.

## Known limitations

- A local, single-user application: no authentication, roles, tenant separation, or hosted deployment. Owner labels describe work queues, not authenticated accounts. `run.py` binds to loopback. Do not expose this server publicly as-is.
- Website and Email are source labels, not actual inbox integrations. No email or WhatsApp is sent, even after approval.
- Rules extraction covers common English patterns. It can misinterpret negation, multiple services, complex budget ranges, or context. Exact calendar dates, non-INR normalisation, attachments, and multilingual extraction are not implemented.
- Human edits must remain supported by a source quotation. Facts absent from the original message cannot be added as if they appeared there.
- Identical messages are duplicates, even if two different people sent them. Different messages from the same person are separate leads. Production deduplication should include source message IDs and contact-aware matching.
- The earliest affirmative service match is selected locally. Simple negations are skipped, but complex context still needs review. Scoring gives points for a supplied timeline, not for urgency or feasibility. Risk flags are explanatory heuristics and do not silently rewrite saved scores.
- No background queue: optional AI capture waits for a bounded provider call. No automatic retry loop or multi-process job scheduling.
- Workflows run manually from reviewed snapshots, rather than from a background event engine. They support an AND condition set and whitelisted property updates, not arbitrary code or a general DAG. One snapshot changes at most 100 records and expires after ten minutes.
- Task sequences do not monitor an external inbox or send outreach. They preserve manual follow-up fields rather than overwriting them. Archived enquiries must be restored or their sequence stopped.
- Search inspects at most 1,000 recent records per request. Identity analysis checks up to 500 records, 5,000 candidate pairs, and 100 returned suggestions. Similarity scores are heuristics and can produce false positives. No external contact enrichment or proprietary predictive model is bundled.
- Insight budgets are the sum of stated lower-bound INR amounts, not revenue forecasts. Recurring and one-off budgets are not made comparable.
- Audit events are useful local history, not a tamper-proof compliance ledger. The local database is not encrypted.

## With more time

First, run real phone acceptance tests and build an anonymised evaluation set with spoken amounts, spelled-out email, Hinglish, negation and conflicting details. Measure field accuracy and incorrect qualification rates. Next, add message-specific source IDs, an authenticated operator workspace, retention controls, a durable worker and a tested CRM outbox. External outreach should remain explicitly authorized. Calibrate the playbook using actual outcomes rather than treating a demo score as a learned prediction.

## Tools and references

Python, FastAPI, Pydantic, SQLite, HTTPX, vanilla JavaScript/CSS, pytest, and optional Playwright/OpenAI. No existing CRM codebase was copied. AI coding assistance was used to implement and review this project; review and understand the code before presenting it as your work.

The design separates lead-fit signals from extraction, informed by [HubSpot’s explanation of lead scoring](https://knowledge.hubspot.com/scoring/understand-the-lead-scoring-tool). Implementation references: [FastAPI testing](https://fastapi.tiangolo.com/tutorial/testing/), [Python SQLite](https://docs.python.org/3.11/library/sqlite3.html), and [OpenAI structured chat outputs](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create).

See [the phone walkthrough](docs/DEMO-V4.md), [the v3 recording walkthrough](docs/DEMO-V3.md), [design references](docs/DESIGN.md), and [public techniques adopted](docs/BENCHMARK-AND-ALGORITHMS.md). Build `Relay-Submission-v4.zip` with `python scripts/package.py`; databases, logs, secrets, dependencies, and failed-run screenshots are excluded.
