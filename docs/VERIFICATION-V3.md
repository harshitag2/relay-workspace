# Relay 3 verification

Verified locally with Python 3.11, headless Chrome 158, and Playwright 1.62.1. No paid AI call was made.

## Backend

**53 tests passed.** The machine-readable report is [backend-results.xml](screenshots/v3/backend-results.xml).

Tests cover the existing capture/review/import workflow plus known edit-distance and Jaro–Winkler values, typo retrieval and exact identifiers, filtered search, ranked queue contributions, non-destructive identity decisions, policy preview/publication/recompute, unchanged-score no-ops, stale batch rollback, workflow revision/expiry guards, idempotent runs, tag limits, sequence delays and state transitions, archived-record restrictions, and self-hosted API documentation.

The final run used:

```powershell
python -m pytest -q --basetemp=data/test-v3-05 --tb=short --junitxml=docs/screenshots/v3/backend-results.xml
```

## Browser

**45 scenarios passed across two suites.**

- [20 enterprise scenarios](screenshots/v3/browser-check.json): intelligence, reviewed contact decisions, typo search, global search, stale workflow rejection, saved custom rules, policy impact and publication, explicit recompute, custom task sequences, pause/resume/progression, reload persistence, all ten mobile views, and local API GET/POST requests.
- [25 foundation regressions against the v3 UI](screenshots/v3/foundation/browser-check.json): capture, source highlighting, draft preservation, approval resets, notes, outage recovery, due tasks, bulk undo, drag/drop, CSV intake, duplicates, theme persistence, mobile layouts, HTML escaping, and deep links.

The enterprise suite intentionally produces one HTTP 409 by changing a record after preview. It verifies that no run applies and that the UI explains the conflict. No unexpected JavaScript, HTTP, or content-security errors were accepted.

Both suites start an isolated server on port 8001 with a separate database under ignored `data/`. They do not use or reset the live workspace.

## Scope and limitations

The fixed extraction dataset still reports **12/14 cases** with calendar-date and written-amount gaps visible. That is separate from the application tests and is not a production accuracy estimate.

[The synthetic benchmark](BENCHMARK.json) uses 1,000 fictional records. Timings are a single local measurement, not a vendor comparison or service-level promise. Live provider credentials, multilingual accuracy, enterprise permissions, external sending, distributed execution, and hosted deployment were not verified.
