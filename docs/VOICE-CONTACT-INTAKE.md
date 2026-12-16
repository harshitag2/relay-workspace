# Name, contact confirmation and complete-call intake

The saved Vapi playbook now collects consent, the caller's name and one follow-up email or phone before deeper project discovery. It reuses volunteered details and asks only for missing fields. It reads the contact back and waits for confirmation, accepts corrections, and leaves declined or unclear information missing. The opening and closing do not claim that a CRM write has already happened. Use Relay's `/voice-test` page for the saved-agent test; refreshing the Vapi dashboard alone does not establish which prompt the actual call used. See [the saved-agent fix](SAVED-AGENT-TEST.md).

## Grounded conversational extraction

Voice replies are often short: the assistant asks for a name and the caller says only `Alex Morgan`. The receiver uses the previous assistant question as context, while every fact's evidence remains an exact customer quotation. A bare name without a name question, the assistant's suggested identity, and an isolated yes do not supply identity facts.

Explicit spoken formats such as `alex at example dot com` and spaced/spoken phone digits are normalized by shared deterministic formatters. The original quotation remains in the record; grounding accepts only the exact supported transformation. Missing email domains, spelling, country codes and incomplete phone numbers are not guessed. Standard email notation in the model's read-back works with Vapi's default speech formatting. Explicit international `+` numbers and Indian ten-digit mobiles are supported in voice answers.

Contact confirmation requires an already customer-supplied value, a matching assistant read-back and an immediately following affirmative customer answer. A wrong read-back, a refusal, a correction awaiting confirmation or a hang-up before confirmation keeps the call incomplete. A later rejection cancels earlier contact confirmation. Names, a chosen contact, service, an explicit INR budget and timeline form the required brief; company is optional.

## Complete calls save as New enquiries

After an authenticated final call report is persisted, the receiver applies the active local policy and checks completeness. A complete, confirmed brief creates or links one **New**, unapproved enquiry with quoted facts, a draft reply and a call audit event. It does not send outreach, approve a reply or move a record to Qualified. Incomplete and truncated reports remain in the journal for explicit review; manual partial intake remains available. Demo loading does not trigger auto-save.

The call report and CRM link are idempotent. If a process stops between report persistence, lead creation and linkage, repeating the final report can repair the link through the existing fingerprint deduplication. Existing enquiries are not silently rewritten. Prior user calls and the nine existing enquiry rows were preserved during deployment; an old transcript with no name/contact cannot become complete retroactively.

## Verification and live status

- **165 backend tests passed**: [JUnit report](screenshots/v4/contact-intake-backend.xml). Cases include names from question context, spoken contact normalization, invalid/declined answers, corrections, matching confirmation, no future-data borrowing, complete auto-save, duplicate delivery, and process/credential handling.
- **15 browser scenarios passed**: [browser report](screenshots/v4/voice-browser-results.json). An isolated authenticated fixture report creates a complete enquiry; the UI shows its normalized name/email and linked record. Other scenarios preserve the original review and outbound-approval behavior. These browser checks make no actual audio or telephone calls.
- The latest playbook was applied to the saved assistant and read back through the provider API. The voice, transcriber and authenticated server configuration were preserved. The live receiver passed public health, unauthorized rejection and authenticated diagnostic probes after reload.
- A fresh text-only provider rehearsal returned HTTP 402: Vapi requires a card on file for its chat endpoint. The new prompt's fresh audio conversation has not been verified. The prior user-operated browser call remains a verified earlier integration test; it does not prove the new conversation sequence. No billing setting was changed.

When the user selects **Keep Relay connected**, the private key remains only in the identified operator process's environment until that process exits. It is not written to a file, command argument, transcript or source archive. The receiver gets only its webhook service secret. This permits later provider configuration/read-back work without another key entry during the same runtime session.

References: [Vapi email collection and read-back](https://docs.vapi.ai/assistants/email-address-reading), [Vapi prompting guide](https://docs.vapi.ai/prompting-guide), [Vapi chat API](https://docs.vapi.ai/api-reference/chats/create).
