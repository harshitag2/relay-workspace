# Local masked-key assistant setup

Use this fallback when dashboard browser automation is unavailable. It configures one existing assistant through Vapi's documented GET/PATCH API; it does not create phone numbers, place calls or send customer messages.

```powershell
python scripts/configure_vapi.py --gui --assistant-id YOUR_ASSISTANT_ID
```

The local window asks for a private Vapi API key. It masks input, clears the field before submitting and keeps the key in memory for this operation only. It does not write the key to an environment file, receipt, log or chat. Enter it locally, then choose **Configure assistant**. Closing the window before applying cancels setup.

The helper applies `docs/voice-assistant.json`: Relay's name, English intake prompt, opening disclosure/permission request, model, five-minute limit, transcript enablement and recording disablement. It preserves the existing voice, transcriber and webhook configuration. A provider GET before applying checks for concurrent edits; a GET after saving verifies the resulting settings. There is no automatic PATCH retry. If a timeout occurs while saving, inspect the Vapi dashboard before trying again.

Redacted previous settings and a non-secret verification receipt are stored under ignored `data/vapi-setup/`. The previous-settings snapshot is a reference, not a complete restore file: credentials are redacted and unrelated settings are omitted. No stored customer call data is read by this helper. The supplied private key is not installed into the running Relay server; live phone integration still needs the separate server environment and HTTPS receiver described in [VOICE_SETUP.md](VOICE_SETUP.md).

For a terminal with hidden input, omit `--gui`. Use `--plan` to print the proposed template without contacting Vapi or asking for credentials.

The helper has six tests using HTTPX mock transports: target selection and secret redaction, invalid inputs, access errors, concurrent edits, ambiguous saving without retries, and verification failure. They do not prove a live account update succeeded. Check the local receipt for `status: verified` and refresh the dashboard after a real setup run.

Official references: [Get assistant](https://docs.vapi.ai/api-reference/assistants/get), [Update assistant](https://docs.vapi.ai/api-reference/assistants/update).
