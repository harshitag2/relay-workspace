# Local live-phone connection session

The local connector at `scripts/connect_vapi_phone.py` keeps the Vapi private key in process memory, reads the account's phone inventory, starts the restricted receiver, opens a temporary Cloudflare HTTPS tunnel and verifies public reachability and bearer authentication. It then creates one custom Vapi bearer credential, attaches it to the saved assistant's server URL, and reads the saved settings back. The normal workspace on port 8000 is never tunneled.

No phone number is provisioned or purchased. Free Vapi numbers are inbound-only. To make an outgoing call, import a supported carrier number in the Vapi dashboard; the connector only offers active imported Twilio, Telnyx, Vonage or bring-your-own numbers. Select the line and choose **Connect selected phone line**. This explicitly changes its inbound assistant routing to Relay, verifies the result and restarts only the identified Relay process with credentials in its environment and the authorized test destination in its allowlist. A SQLite backup precedes the restart. Choosing a line assigned to another assistant changes that line's routing, as shown by the selection label.

The connection button does not dial. A real test call is a separate, authorized action through Relay's existing prepare/confirm endpoints. Destination restrictions, carrier trial restrictions, account credit and international permissions can still prevent a call. Never automatically retry an ambiguous call-creation response.

## Required local components

- The ordinary Relay Python requirements, including `psutil` for checking the exact process identity before restart.
- The official Windows x64 `cloudflared` 2026.12.0 executable at ignored `data/bin/cloudflared.exe`. The connector checks SHA-256 `d0e5ea55d46d0d28e5b55029f5a960b08751594634eb75e43652aeeb0082bcba`, matching the official GitHub release asset digest. This executable is excluded from submission archives.
- An existing assistant and a private key belonging to its Vapi organization.
- A local JSON target file with a `number` field containing the authorized E.164 test number. Keep it under ignored `data/`.

Launch the connector using the actual verified current Relay process ID:

```powershell
python scripts/connect_vapi_phone.py --assistant-id YOUR_ASSISTANT_ID --operator-pid YOUR_RELAY_PID --target-file data/authorized-call-target.json
```

The current window is **Relay · Webhook & Twilio setup**. It verifies public HTTPS before enabling key entry. **Connect webhook** requires only the Vapi private key; a Twilio account is not required for that step. The Twilio fields and **Import Twilio & connect phone** are separate and optional. Import reads back the existing carrier line, preserves its SMS routing with `smsEnabled: false`, and connects voice routing to Relay. No number is purchased. Without an imported carrier line, outgoing phone calls remain unavailable. A Vapi dashboard browser voice test does not require a carrier number, while a free Vapi number is US/inbound-only.

The connection window masks secrets and clears entries before use. It never writes private keys or bearer secrets to configuration files, receipts or command arguments. The Vapi key remains in the connector and restarted operator processes only. Twilio credentials, if entered for import, are sent to Vapi as part of its stored carrier integration. The receiver gets the webhook secret and assistant ID, not the Vapi API key. Environment credentials are not installed permanently; they must be supplied again after these processes exit.

Public verification failures can be retried without entering a key. Probe diagnostics at `data/phone-connection/public-probe.json` contain only attempt/status information, never the bearer secret. `connection-window.json` records the current stage and sanitized failure information. The previous failed one-session window lacked this recovery path and was replaced before another key entry.

## Status and limitations

Non-secret progress is recorded at `data/phone-connection/connection.json`. `webhook_verified` means the provider configuration was saved and read back; `public_receiver_verified` means setup's own HTTPS probes checked health, rejected an unauthenticated POST and accepted an authenticated ignored test event. These probes do not prove that Vapi has delivered a real call report. `connected` additionally means an imported line is routed and the restarted operator has its calling configuration. Only a real call and report establish end-to-end phone behavior.

`webhook_connected_no_outbound_number` means the webhook work completed but no eligible imported caller line exists. Import your carrier line, then use **Reload phone numbers** in the same window. The key stays in memory for this session; do not close the window if you want to reuse it.

The tunnel URL is temporary and depends on the local receiver and `cloudflared` staying running. It is a test/development connection, not a persistent deployment. Closing the connection window does not automatically stop the separately launched receiver, tunnel or operator. The custom bearer credential and saved webhook remain in Vapi; reconfigure them if the tunnel URL changes. No automatic credential-deletion or provider-resource cleanup runs.

Eleven connection tests use mocked HTTPX responses to cover the exact webhook credential schema and read-back verification, empty inventory without purchases, free-number rejection for outgoing calls, selected-line routing, unknown-line rejection, tunnel URL validation, ambiguous credential creation without retries, credential validation/idempotency/SMS preservation for Twilio imports, and positive/negative public authentication probes. Together with six assistant-setup tests, these are separate from real phone acceptance testing.

References: [Vapi server authentication](https://docs.vapi.ai/server-url/server-authentication), [Vapi phone restrictions](https://docs.vapi.ai/free-telephony), [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/), [official cloudflared release](https://github.com/cloudflare/cloudflared/releases/tag/2026.12.0).
