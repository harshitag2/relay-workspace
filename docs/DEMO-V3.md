# Relay 3: a 3-minute technical walkthrough

Run `python run.py`, open http://127.0.0.1:8000, and load the fictional sample workspace. All sample companies, ownership, stages, and dates are demonstration data.

**0:00–0:25 — Problem and work queue**

“Relay gives a small agency a reliable way to turn inconsistent enquiries into reviewed next steps.” Open Intelligence and explain the separate fit, urgency, waiting, freshness, and review contributions. It prioritises work rather than claiming a learned conversion probability.

**0:25–0:50 — Retrieval and identity quality**

In Search lab, try `Studo Bloom` and show the tolerated typo. Combine text with a filter such as `service:Ecommerce min:50000`. In Contact quality, create the fictional matching example, inspect its evidence, and link it. Show that both originals remain separate and that the decision can be revised.

**0:50–1:35 — Workflow execution**

Open Automations and select “Review incomplete enquiries.” Preview changes. Explain that the snapshot includes record and workflow versions and expires after ten minutes. Point to the proposed owner, stage, tag, and follow-up changes. Apply it and show the run receipt. Explain idempotency: a repeated token returns the receipt; a stale version blocks the entire run.

**1:35–2:05 — Policy sandbox**

Open Playbook, change a minimum, and preview impact. Publish a revision and explain that old scores remain saved. The separate “Apply saved scores” action performs version-checked recomputation while preserving source, reply, approval, and stage.

**2:05–2:35 — Task state machine**

Open Sequences. Show the steps and relative delays, enrol an enquiry, complete the first due task, and pause/resume. Explain that the step list is snapshotted and progress persists across reload. Nothing is sent; the sequence is an explicit human task process.

**2:35–3:00 — Engineering evidence**

Show the backend and browser verification reports, the self-hosted API explorer, and the synthetic benchmark. Mention one real limitation: matching is heuristic, search is bounded, and there is no trained sales predictor or external enrichment network. Describe the next production step as an evaluation dataset and authentication, rather than another decorative feature.

Be ready to explain BM25, bounded edits, Jaro–Winkler, optimistic versions, atomic SQLite transactions, snapshot expiry, run receipts, and valid sequence state transitions. Public product references and the exact scope of each independent implementation are in [BENCHMARK-AND-ALGORITHMS.md](BENCHMARK-AND-ALGORITHMS.md).
