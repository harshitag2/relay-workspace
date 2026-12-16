# Saved-agent browser test

## Observed failure

The second user-operated browser call completed and its authenticated final report reached Relay. It contained three customer turns about a portfolio website, but no name, email, phone, budget or timeline. Relay correctly retained the incomplete report without creating an enquiry. The nine existing enquiries were preserved. This is a statement about the provider artifact, not a conclusion about what the user remembers saying.

Checking only the saved assistant was insufficient. Its v5 prompt and opening were correct, but the actual dashboard-created call contained `assistantOverrides`: a `Hello.` opening and a 100-character blank-template system message replaced the saved 3,858-character intake prompt. The call's effective system message matched that override. Refreshing the dashboard alone was not a demonstrated remedy.

## Direct test in Relay

Open `http://127.0.0.1:8000/voice-test` from the local operator runtime. Choose **Start voice conversation** and grant microphone permission. The expected opening asks permission to discuss the project and save a text summary. The assistant should then ask for a full name, one email or phone, confirm the supplied contact, collect service/budget/timeline, and recap before closing. End the call after the recap. The page waits for the matching provider call report and shows either its saved enquiry or the remaining fields and journal link.

Before Start, the page fetches only local connection information. On Start, Relay reads the saved assistant from Vapi and checks its identity, system messages and first message against `docs/voice-assistant.json`. A mismatch prevents call creation. The browser receives a public HS256 JWT expiring in 120 seconds, restricted to the exact local origin and assistant ID. Vapi's `allowedAssistantIds` restriction rejects transient assistants and prompt/first-message overrides. The SDK starts with the saved ID and no assistant overrides. The private signing key remains in the operator process environment, never browser JavaScript or the source archive. No extra account, card or phone carrier is needed beyond available Vapi browser-call access and credit.

The MIT-licensed Vapi Web SDK 3.1.1 is self-hosted, with dependency licenses in `static/vendor/VOICE-LICENSES.txt`. Rebuild with `npm install` followed by `npm run build:voice`. Build versions and SHA-256 are recorded in `static/vendor/voice-sdk-build.json`. The voice page has its own restricted network/media CSP; the rest of the workspace retains its local-only policy.

## Verification boundary

- **176 backend tests passed**, including 11 new browser-session tests: signature/expiry, public-only claims, origin checks, forbidden client overrides, saved-prompt mismatch, provider failure sanitization and page-load behavior. See [JUnit report](screenshots/v4/saved-agent-backend.xml).
- **9 browser checks passed** with the real vendored SDK loaded under CSP and the call transport mocked: explicit Start, no prompt overrides, safe captions, End/report matching, saved and incomplete outcomes, mismatch blocking, microphone failure, mobile fit and browser errors. See [browser report](screenshots/v4/saved-agent/browser-results.json).
- These automated checks made **zero real calls**. A fresh microphone conversation through this page remains an acceptance step for the user; the failed dashboard transcript cannot establish that the new prompt or contact capture worked in real audio.
- The local operator was restarted with its existing in-memory connection. The live voice page and saved-v5 session verification returned HTTP 200; the generated public token had the exact origin/assistant restrictions and 120-second lifetime. All nine existing enquiry rows and both call rows were unchanged. The gateway and public receiver were preserved. Creating this session did not start a call.

References: [Vapi JWT authentication and restrictions](https://docs.vapi.ai/customization/jwt-authentication), [assistant overrides](https://docs.vapi.ai/assistants/assistant-overrides), [Vapi Web SDK](https://github.com/VapiAI/client-sdk-web).
