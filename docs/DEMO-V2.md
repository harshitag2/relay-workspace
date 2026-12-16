# Relay 2: 3-minute submission walkthrough

Run `python run.py`, open http://127.0.0.1:8000, and load the fictional sample workspace. Use a desktop browser around 1440px wide. The original message examples and all seeded assignments, stages, notes, and follow-ups are demonstration data.

**0:00–0:20 — Problem and overview**

“A small agency needs to turn inconsistent enquiries into a clear follow-up workflow. Relay handles intake, explains qualification, and keeps review decisions next to their evidence.” Point to the overview’s real record counts and attention queue.

**0:20–0:55 — Evidence and judgment**

Open Ananya Shah from the inbox or quick find. Click the budget quotation to highlight it in the source message. Explain the score breakdown. Open the reply tab, edit the draft, and save and approve. Nothing is sent. Show that editing and saving changed wording resets approval.

**0:55–1:25 — Ownership and follow-through**

Assign the record, set a follow-up date and next step, and save properties. Open Follow-ups. Show completion and the resulting note in the record activity. Explain that owner labels represent local work queues, not a simulated authenticated team.

**1:25–1:55 — Batch intake and reversible actions**

Open Import and try the sample CSV. Show the row preview and duplicate or invalid-row detection. Import valid rows. Select two enquiries, change their stage or owner, then undo. Move a pipeline card to another stage. Explain that version checks protect concurrent changes and that a stale batch rolls back completely.

**1:55–2:25 — Failure recovery**

Open Dev Patel, the sample fallback enquiry. Show the intact source message and fallback banner, then retry locally. Activity records the recovery. If already recovered, capture a distinct enquiry with “Simulate provider outage” selected. Identical messages intentionally reopen the existing record.

**2:25–3:00 — Reliability and limits**

Open Activity & reliability and run the 14-case local extraction dataset. Explain why exact calendar dates and written-out currency amounts remain visible as known gaps. Show one negation or instruction-like-content signal. End with the architecture: same-origin FastAPI, transactional SQLite, conservative extraction, optional grounded AI, and human-approved replies.

For technical discussion, be ready to explain the schema migration, duplicate fingerprint, optimistic record version, atomic import and bulk update, and the difference between exact quotation checks and semantic correctness. A live OpenAI key is optional and was not exercised in the included verification.
