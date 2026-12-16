# Relay phone agent

Relay connects a saved **Vapi phone assistant** to the enquiry workspace. Inbound calls happen on the provider's phone line. Outbound calls require a prepared request and a separate explicit approval. The current build has been tested with mocked provider responses and authenticated webhook fixtures, **not a real telephone call**.

## 1. Configure the assistant and phone line

Create a Vapi account, a saved assistant, and a supported phone number (or import a supported telephony provider number). Number availability, destination support and fees depend on the provider account. Relay does not provision or purchase resources.

Use `docs/voice-assistant.json` as a starting configuration. Select a currently supported voice and transcriber in the Vapi dashboard. The initial playbook is English. Hindi/Hinglish requires compatible speech providers and separate real-call tests; the local extraction rules are optimized for English, explicit INR amounts and relative timelines. Spelled-out emails, spoken money and mixed-language facts may need correction in the enquiry drawer.

To apply the playbook to an existing assistant with a local masked API-key window, use [the configuration helper](VAPI-LOCAL-SETUP.md). It preserves your existing voice, transcriber and webhook and verifies the saved assistant. It does not place a test call or install credentials into Relay.

The assistant identifies itself as AI, asks permission to discuss the enquiry and save a text summary, collects name and one confirmed contact before the project brief, then hands the brief to a human. It has no CRM mutation, pricing, booking, transfer or messaging tools. After the call, the receiver auto-saves only complete confirmed briefs as New enquiries. Incomplete calls remain for review. It cannot promise delivery dates or confirmed meetings. Set a five-minute maximum duration; provider audio recording is disabled in the template. Check the saved configuration in the dashboard before enabling outbound. See [contact intake](VOICE-CONTACT-INTAKE.md).

## 2. Configure server environment variables

Set these in the shell/process manager that starts **both** Python services. `.env.example` is documentation and is not automatically loaded. Never paste private keys into the browser or commit them.

```powershell
$env:VAPI_API_KEY = '<private Vapi API key>'
$env:VAPI_ASSISTANT_ID = '<saved assistant ID>'
$env:VAPI_PHONE_NUMBER_ID = '<provider phone number ID>'
$env:VAPI_WEBHOOK_SECRET = '<random secret of at least 32 characters>'
# Enable outbound only when ready for an explicitly authorized test call:
$env:RELAY_VOICE_OUTBOUND_ENABLED = 'true'
$env:RELAY_VOICE_ALLOWED_NUMBERS = '+919876543210'
# Optional absolute shared database path, identical in both services:
# $env:RELAY_DB = 'C:\path\to\relay\data\relay.db'
```

Use your own authorized number in the allowlist. Multiple E.164 numbers can be comma-separated. Generate the webhook secret with a cryptographically secure random generator. Do not use the placeholders above as real credentials.

## 3. Start the local workspace and restricted receiver

```powershell
python run.py
# In a second shell with the same environment and working directory:
python run_voice.py
```

The operator workspace stays at `http://127.0.0.1:8000/#voice`. Publish **only port 8002** through an HTTPS reverse proxy or tunnel. Do not expose port 8000: this local application has no user authentication or tenant separation. The separate receiver has only `GET /health` and `POST /vapi/webhook`; it exposes no lead, dialing, filesystem or operator endpoints. Both services must access the same SQLite database on the same host; do not run separate ephemeral databases on different machines.

In Vapi, create a **Bearer Token custom credential** with header `Authorization`, bearer prefix enabled, and token equal to `VAPI_WEBHOOK_SECRET`. Set the saved assistant's `server.url` to `https://YOUR_RECEIVER_HOST/vapi/webhook` and its `server.credentialId` to that custom credential. Subscribe to `status-update` and `end-of-call-report`. Attach the assistant to your incoming phone number.

Set the server URL on the **saved assistant**, rather than overriding it in each call request. Vapi's current documentation notes that org credentials may not be attached to server URLs supplied inline with a call request. Relay deliberately sends only the saved assistant ID when dialing.

The receiver rejects missing/wrong secrets, unapproved assistants, unsupported call types, malformed events and payloads larger than 256 KB. It authenticates before reading content and persists locally before acknowledging. It stores bounded, attributed customer/assistant turns, call identity, end reason, duration and cost when supplied. Limits: 300 turns, 4,000 characters per turn, 24,000 characters total, and 12,000 customer characters for extraction. Truncation is flagged and disables automatic intake; create a manual enquiry from a reviewed excerpt instead. It discards raw payloads, recording URLs, provider prompts and audio. Transcripts and authorization notes remain in the local database until managed by the operator; there is no automatic retention/deletion job.

## 4. Verify inbound, then outbound

1. Open **Phone desk → Connection & agent** and check configuration. A "Present" check indicates environment configuration, not a verified provider connection.
2. Make an authorized inbound test call to your provider phone number. Confirm the assistant disclosure and permission request, speak a short enquiry, and hang up.
3. Check Vapi's webhook log and Relay's journal. Review the transcript and evidence. Complete confirmed calls are saved as New enquiries; **Review complete · Save enquiry** also supports explicit intake of partial reports, preserving customer speech as the source. Agent questions are excluded from extraction. Unattributed transcripts cannot be saved as enquiries. Facts can be corrected in the existing drawer.
4. For outbound, enter an allowlisted E.164 number and authorization note. Preparing does not call. Review the exact number, tick the approval, then choose **Place phone call**. This is a real billable operation. Relay never dials from page load, demo, import, workflow or background timer.

The demo report is a fixed fictional conversation with no recorded audio. It never calls Vapi and is labelled **Phone demo** if saved to the CRM. It is excluded from real-call metrics.

## Delivery, retries and limits

- Duplicate final reports are idempotent by provider call ID. Out-of-order status events do not overwrite a final report. Complete confirmed reports can create a New enquiry; incomplete reports remain for review. Reports never overwrite existing CRM records.
- A prepared request expires after five minutes. Each approval can make at most one provider POST. There is a 10-attempt UTC daily limit and a two-minute per-number cooldown. These count attempts, not successful calls; they do not bound inbound usage or provider account costs. Configure provider spending limits separately.
- A timeout/error while dialing is **unknown**, because the provider may have accepted the call. Relay never retries it automatically. Check the provider call log first. If a report includes Relay's call metadata it can reconcile the pending request. A process crash after the provider request may leave `submitting`; treat this as ambiguous too.
- **Sync provider** performs a read-only provider GET for a known call ID. It can recover a missed report from retained attributed messages. An ended call without retained messages stays "Awaiting report" rather than being marked as an empty final report. Provider retention settings can make recovery impossible. The receiver does not support Vapi HMAC credentials; configure the documented bearer credential.
- "Report received" does not mean a successful conversation: check end reason and customer turns for unanswered, declined, voicemail or failed calls. Relay neither infers consent from speech nor performs diarization. Operator review is required. No live transcript streaming or human transfer is implemented.
- The downloaded assistant configuration is a starting template. Provider controls, languages, interruptions, speech quality, authentication delivery, end reasons, and real costs still need a live acceptance test with your account.

## Official references checked 16 December 2026

- [Phone calls](https://docs.vapi.ai/quickstart/phone)
- [Create call API](https://docs.vapi.ai/api-reference/calls/create)
- [End-of-call report and delivery behavior](https://docs.vapi.ai/server-url/end-of-call-report)
- [Server authentication and saved server URLs](https://docs.vapi.ai/server-url/server-authentication)
- [Assistant configuration](https://docs.vapi.ai/api-reference/assistants/create)

## Browser voice tests without a carrier

The authenticated receiver also accepts `webCall` reports for the configured assistant. They appear as **Browser voice test** in the journal, and reviewed intake uses the source **Browser voice**. No phone number or Twilio account is required. Open Relay at `/voice-test`, choose **Start voice conversation** and allow the microphone yourself. The provider account still needs available usage credit. Relay verifies the saved prompt before issuing a two-minute public token restricted to this origin and assistant ID. The private key stays in the local operator process. Browser reports retain the same secret, assistant whitelist, size limits, customer-only extraction and duplicate protection as phone reports. Complete confirmed briefs auto-save as New enquiries; incomplete reports remain for review. See [the saved-agent test fix](SAVED-AGENT-TEST.md) for the dashboard override failure and verification limits.

Configuration verification and an authenticated HTTPS probe do not establish that an actual browser voice conversation happened. Check the real call status, completed report and user feedback after the test.
