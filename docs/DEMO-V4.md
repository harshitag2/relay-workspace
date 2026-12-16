# Relay phone desk: two-minute walkthrough

This demonstration uses a **fictional report**, not a live call. Say that clearly. No audio is played, no recipient is dialed and no provider request is made.

1. **0:00–0:20 · The problem.** Open `/#voice`. Explain that phone enquiries often lose important details between a conversation and the CRM. The journal is the handoff point between the phone assistant and a human.
2. **0:20–0:50 · Listen and inspect.** Choose **Load demo report**. Show the attributed conversation beside the customer brief. The budget and timeline include exact quotations. Only customer speech enters extraction; the assistant's suggested questions are excluded. The deterministic score uses the currently published playbook.
3. **0:50–1:15 · Human review.** Choose **Review complete · Save enquiry**. Show the source labelled `Phone demo`, editable grounded facts, unapproved reply, follow-up properties and audit event. Return to the phone desk: the saved enquiry is linked. Replaying the sample or saving again does not duplicate it.
4. **1:15–1:40 · Real integration.** Open **Connection & agent**. Explain that a saved Vapi assistant handles the actual phone audio. The narrow authenticated receiver takes status and final report events. Download the assistant playbook and open the setup guide. Real phone credentials and an HTTPS receiver are required; they have not been configured or live-tested in this demonstration.
5. **1:40–2:00 · Failure design.** Explain the separate prepare/approve action for outbound calls, number allowlist, expiring single-use requests and no retries after ambiguous provider outcomes. Reports are idempotent; a known call can be reconciled by a provider GET. The local operator workspace is never exposed as the public webhook.

For a real phone demonstration, first complete [VOICE_SETUP.md](VOICE_SETUP.md), call your own configured line, verify the disclosure and consent flow, inspect the provider webhook log, then review the resulting report. Do not describe a fixture or intercepted browser response as an actual call.

Useful questions to be ready for: What if the customer refuses? What if the call never connects? What if the webhook is late or duplicated? What if the provider times out after accepting an outbound request? Which speech languages are tested? Where do transcripts live? Explain the documented limits and show the actual state, rather than claiming every path is solved.
