# Relay: 2–3 minute walkthrough

Start `python run.py`, open http://127.0.0.1:8000, and load the demo workspace. Use a desktop browser at around 1440px wide. The enquiries are fictional. Run `python -m pytest -q` beforehand so you can describe the checks honestly.

**0:00–0:20 — State the problem**

“Small agencies get inconsistent enquiries. Sorting them, chasing missing details, and following up takes time. Relay turns a message into a clear next step, with reasoning a person can inspect.”

**0:20–0:55 — Show a complete enquiry**

Open Ananya Shah. Point to the preserved original message, extracted budget and timeline, and exact evidence quotations. Show the 100-point score breakdown. Explain that the rules determine priority; AI is an optional extraction step.

**0:55–1:20 — Show useful handling of uncertainty**

Open Unnamed enquiry, the bakery website request. Show missing budget, timeline, and contact details. Switch to Reply draft. The draft asks for those details instead of inventing them. Edit a sentence, save and approve, and explain that approval records a human decision without sending anything.

**1:20–1:50 — Show failure and recovery**

Open Dev Patel, the simulated outage example. Show the fallback banner, intact message, and extracted details. Click Retry with Local rules. Show the updated engine and Activity history. Explain that a real timeout or invalid AI output follows the same fallback path.

If this example was already recovered, capture the “AI outage recovery” scenario with “Demonstrate an AI outage” selected. If the original message already exists, append a factual sentence such as “A catalogue review is also available.” before submitting so it becomes a new message rather than an exact duplicate.

**1:50–2:15 — Show the working workflow**

Move a lead to Qualified. Show the pipeline. Return to capture, choose the exact same scenario, and submit it again: Relay opens the existing record instead of duplicating it. Export CSV if time allows.

**2:15–2:45 — Explain the engineering decisions**

“It is a FastAPI application with SQLite and a browser frontend. Mutations and audit history commit together. Version checks prevent stale tabs from overwriting work. The local parser requires no key. Optional AI outputs are schema-checked and grounded in exact quotes. Tests cover concurrent duplicates, fallback, retry, persistence, and approval resets.”

End with one honest limitation and next step: “The local parser needs review for negation and multi-service enquiries. I would prioritise an evaluation set before adding more integrations.”

## Submission note template

Relay is a working local enquiry-triage system for a small digital agency. It preserves source messages, extracts evidence-backed facts, explains deterministic priorities, and prepares editable replies for human approval. It includes recovery from AI failure, duplicate prevention, audit history, and automated tests.

Source: [insert your GitHub repository URL]

Demo: [insert your recorded video URL]

Setup and limitations: README.md. Tools used: Python, FastAPI, SQLite, HTTPX, vanilla JavaScript/CSS, pytest, Playwright, optional OpenAI, and AI coding assistance. With more time, I would evaluate on realistic enquiries, strengthen ambiguous-language handling, and add an authenticated source integration with durable processing.
