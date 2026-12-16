# Relay 4 verification

Verified locally with Python 3.11, headless Chrome 158 and Playwright 1.62.1. No actual phone call, paid voice request, account creation, phone-number purchase or public deployment was performed.

## Backend: 81 tests passed

[JUnit report](screenshots/v4/backend-results.xml). The 53 existing tests continue to pass alongside 28 phone integration cases. Coverage includes authenticated narrow receiver boundaries, assistant/type validation, malformed and oversized reports, provider identifier validation, attributed customer-only extraction, reviewed idempotent CRM intake, concurrent intake, report/status ordering, recording URL exclusion, bounded transcript handling, and configuration redaction.

Calling tests use HTTPX mock transports. They cover side-effect-free preparation, exact-number approval, allowlist/configuration gates, expiration, daily attempt limit, cooldown, concurrent confirmation, at-most-one provider POST per approval, ambiguous timeouts, invalid provider responses, report-before-response races and read-only reconciliation with and without retained transcripts. These establish local integration behavior; they do not establish provider acceptance, voice quality or actual telephone connectivity.

```powershell
python -m pytest -q --basetemp=data/test-voice-03 --tb=short --junitxml=docs/screenshots/v4/backend-results.xml
```

## Browser: 58 scenarios passed

- [13 phone-desk scenarios](screenshots/v4/voice-browser-results.json): direct route, no page-load side effect, disabled unconfigured dialing, visibly fictional sample, transcript/evidence/score, reviewed CRM intake, reload persistence, configuration versus live verification, downloadable template/guide, light/dark themes, 390px layouts, escaped transcript HTML, and the two-step outbound approval/unknown-outcome UI. Outbound browser responses are intercepted. No provider credentials exist in the QA server and no call is placed.
- [20 enterprise regressions](screenshots/v4/enterprise/browser-check.json): intelligence, retrieval, identity review, transactional workflows, versioned policies, manual sequences, original mobile views and local API explorer. One intentional stale-preview HTTP 409 is asserted; unexpected errors are rejected.
- [25 foundation regressions](screenshots/v4/foundation/browser-check.json): capture, quotations, edits and approvals, notes, fallback, follow-ups, batch undo, pipeline moves, CSV validation, duplicates, theme, original mobile views, HTML escaping and deep links.

All browser suites use disposable databases under ignored `data/`, a separate server on port 8001, and their own headless browser. They do not seed, reset or edit the real workspace.

## Existing data preserved

A SQLite backup was created before updating the running app. [The preservation receipt](screenshots/v4/data-preservation.json) compares row counts and SHA-256 hashes for every pre-existing workspace table before and after startup. All match, including the eight existing leads. Voice storage is additive. The live phone ledger starts empty; demo loading is explicit. Outbound calling remains disabled.

## Remaining acceptance work

Create a provider account, connect an appropriate phone number, configure the saved assistant's speech providers and authenticated HTTPS receiver, then make an authorized live test call. Verify disclosure, permission refusal, interruptions, accents, caller audio, voicemail/failed calls, transcript attribution, webhook authentication and delays, provider cost, reconciliation and human review. The initial template is English; Hindi/Hinglish is not verified. The local workspace is unauthenticated and stays on loopback. See [setup and operating limits](VOICE_SETUP.md).

## Browser-report compatibility update

The updated backend suite passes **100 tests**: see [browser-voice-backend.xml](screenshots/v4/browser-voice-backend.xml). The authenticated receiver accepts both phone calls and browser `webCall` events. New cases verify nullable browser customer metadata, correctly labelled browser intake, idempotent report delivery and rejection of other assistants or missing secrets. Existing phone reports with top-level customer data remain supported. This is protocol verification; an actual microphone conversation is a separate acceptance test.

The live receiver was reloaded using only its existing in-memory service configuration. Public health remained HTTP 200, unauthorized POSTs returned 401 and an authenticated diagnostic event returned 200. The eight existing leads were compared before/after and preserved. No automated phone or browser call was placed by these checks.

## Real browser enquiry and budget regression

A subsequent user-operated browser voice call produced an authenticated completed report with five turns and two customer utterances. The local suffix-currency omission was fixed, and the user-authorized transcript was saved through the live enquiry UI. Budget, qualification, draft, audit history, deep-link reload and duplicate protection passed; the eight pre-existing records and source transcript were preserved. The latest backend suite passes **122 tests**. See [the fix and live-flow evidence](BUDGET-EXTRACTION-FIX.md) and [JUnit report](screenshots/v4/budget-suffix-backend.xml). This establishes the tested browser path, not carrier phone connectivity or general speech accuracy.

The name/contact intake update subsequently passes **165 backend tests and 15 voice browser scenarios**. It includes confirmed-contact complete-call auto-save and preserves partial-call review. Provider playbook save/read-back succeeded; the fresh provider chat rehearsal was blocked by its card-on-file requirement. See [the contact update and exact acceptance limits](VOICE-CONTACT-INTAKE.md).
