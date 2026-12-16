# Company benchmark and implementation notes

Relay 3 adopts documented product patterns and public algorithms. This is a local, single-user implementation for a small agency, not a clone of a vendor’s private model, enrichment network, or hosted infrastructure. No vendor code, logos, or screenshots were copied.

| Reference | Documented pattern | Relay implementation |
| --- | --- | --- |
| [Salesforce lead scoring](https://help.salesforce.com/s/articleView?id=000381150&language=en_US&type=1) | Scoring criteria, segmentation, and prioritisation; learned scoring requires historical outcomes. | Explicit policy revisions, impact previews, and a decomposed work queue. No learned conversion probability is claimed without outcome data. |
| [HubSpot sequences](https://knowledge.hubspot.com/sequences/enroll-contacts-in-a-sequence) | Enrolment, timed tasks, and progression tied to task completion. | Immutable task snapshots, delayed manual steps, pause/resume/stop, duplicate-enrolment protection, and durable progress. No outreach is sent. |
| [Attio workflow conditions](https://attio.com/help/reference/automations/workflows/workflows-block-library) | Conditions determine whether a workflow continues and takes actions. | A condition/action editor, readable change previews, version validation, atomic runs, and idempotent receipts. The current matcher uses AND conditions. |
| [Elasticsearch BM25](https://www.elastic.co/docs/reference/elasticsearch/index-settings/similarity) | A standard relevance model that accounts for term frequency and document length. | An independent bounded BM25 implementation with identity-field weighting, exact identifier paths, and per-result explanations. |
| [Meilisearch typo tolerance](https://specs.meilisearch.dev/specifications/text/0117-typo-tolerance-setting-api.html) | Typo handling as an explicit part of search ranking. | One-edit query expansion for eligible words, a bounded linear edit test, and visible corrected terms. Relay is not running the Meilisearch engine. |

[Clay’s waterfall documentation](https://university.clay.com/docs/building-a-data-waterfall) was also reviewed. Paid multi-provider enrichment was not fabricated or bundled: Relay only uses local enquiry evidence and explicitly reviewed relationships. Its optional extraction provider and fallback remain separate from contact verification.

## Search

`retrieval.py` normalises Unicode text, boosts identity fields through term frequency, and computes BM25 with `k1=1.5` and `b=0.75`. For eligible query words, a linear one-edit check proposes bounded alternatives. Trigram Jaccard similarity contributes an identity similarity term; exact identity matches receive a boost. Full emails, phones, and complete record IDs use precise matching rather than common-domain text matches. Ordinary text terms use relevance-ranked OR matching; structured filters use AND.

Results include BM25 contribution, trigram similarity, matched terms, and whether a typo was tolerated. The global command palette uses the same endpoint. Relevance is not a probability or an embedding similarity score. A full Wagner–Fischer edit-distance implementation is included and tested against known cases; bounded query expansion avoids running a full matrix for every candidate word.

## Identity resolution

`resolution.py` blocks candidate pairs by exact contact identifiers or name/company prefixes. Exact email, normalised Indian phone, and Jaro–Winkler string comparisons produce evidence. Distinct supplied emails or phones remain visible as conflicts. A human can link the relationship or mark it distinct. Both originals stay intact; decisions are version-checked, audited on both records, and reflected in record drawers. Links do not imply transitive merging or verified real-world identity.

## Work ordering

The work score combines up to 45 points from saved qualification, 25 from overdue follow-up urgency, 15 from waiting for initial review, 10 from freshness, and 5 from a review signal. Freshness has a 72-hour exponential half-life. Contributions are shown individually. Archived records are excluded. This orders attention rather than predicting a sale.

## Transactional workflow execution

A preview snapshots the workflow revision, each affected record version, and its exact proposed property changes. It expires after ten minutes. Applying it takes a SQLite write transaction, checks every version before changing anything, writes the changes and audit events, and saves a unique run receipt. Replaying the same token returns that receipt. A stale record, changed rule, expired snapshot, or blocked tag limit prevents the entire batch from applying.

There are no arbitrary code actions, hidden sends, or background executions. The UI and API expose this limited run model directly.

## Policy revisions and task state

Policy validation requires four non-negative weights totalling 100, coherent thresholds, and valid service minimums. Publishing appends a revision; it does not silently update leads. Recomputing saved scores checks record and policy versions atomically, preserves source/reply/approval/stage, and skips unchanged qualifications.

Sequence enrolment snapshots the task list and permits one enrolment per template and lead. Each enrolment has a version and explicit active/paused/completed/stopped state. A task can advance only when due and active. Delays start after the previous completion. Duplicate requests cannot advance twice, and archived leads cannot continue tasks. This is a persisted manual state machine, not a distributed workflow scheduler.

## Measured scope

`scripts/benchmark.py` creates 1,000 deterministic fictional records without touching the database or using a provider. [BENCHMARK.json](BENCHMARK.json) records one local run’s timings for ranking, text/identifier retrieval, and the bounded identity matcher. These are hardware-dependent capacity observations, not production latency guarantees or model accuracy results. Retrieval and matching limits are reported explicitly in responses and the UI.

Further production work should start with real, anonymised outcome data and a labelled matching/search evaluation set, then persistence-aware indexing, authentication, tenant isolation, and durable event processing. A proprietary global model cannot be reproduced responsibly from an interface screenshot.
