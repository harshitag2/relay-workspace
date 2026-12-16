# Relay 2 verification

Historical v2 report. For the current build, see [Relay 3 verification](VERIFICATION-V3.md).

Verified locally on Windows with Python 3.11 and headless Chrome 158 using Playwright.

## Automated backend checks

**34 tests passed.** Includes concurrent duplicate insertion, stale-tab conflicts, draft persistence, approval invalidation, grounded corrections, mocked AI calls, outage recovery, INR budget ranges, export safety, and SQLite persistence. Version 2 adds migration preservation, timezone validation, assignments and notes, atomic bulk updates and undo conflicts, import preview/commit validation and duplicates, risk signals, and evaluation data isolation.

The first attempt could not use this environment’s shared system temporary directory. Tests were rerun successfully with temporary databases under the ignored project `data/` directory:

```powershell
python -m pytest -q --basetemp=data/test-upgrade-03 --tb=short
```

## Browser workflow

**25 browser checks passed**, including evidence highlighting, unsaved reply preservation during property changes, approval resets, keyboard commands, corrections, notes, outage recovery, follow-up completion, bulk update and undo, drag and drop, CSV preview and commit, duplicate capture, evaluation results, scoring policy, theme persistence, all seven mobile views, HTML escaping, and record deep links. No browser JavaScript or content-security errors were recorded.

`scripts/workspace-check.cjs` launches its own isolated server and database. Current screenshots and the machine-readable report are in `screenshots/v2/`; the earlier screenshots are historical v1 artifacts. Set `CHROMIUM_PATH` to use an existing Chromium installation. `PLAYWRIGHT_MODULE` optionally selects an installed package path; otherwise normal Node resolution is used.

The in-product extraction dataset is a separate check: **12 of 14 cases pass**, with exact calendar dates and written-out money amounts deliberately left visible as known gaps. This small dataset is not a production accuracy estimate. The backend tests check that those limits remain reported honestly.

## Limits of this verification

No paid live OpenAI call was made. Provider HTTP responses and failures were mocked. This verifies the integration contract and recovery behaviour, not model quality, account credentials, or model availability. A representative language evaluation set and production hosting review remain future work.
