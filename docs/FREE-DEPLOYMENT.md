# Live free deployment

Relay is live at **https://relay-workspace-ttxe.onrender.com**.

- Web service: `srv-dchcivdg1s2s73c22s60`, **free**, Singapore.
- Postgres: `dpg-dchcillg1s2s73c224t0-a`, **free**, Singapore.
- Deployment: `dep-dchcivtg1s2s73c22v6g`, status **live**.
- Source commit: `aaaa480b5492e313680de1a79572f27698e4c9c5`.
- Existing Render services were preserved; no paid service, disk, domain, payment method or workspace upgrade was created.

## Access

Open the service's [Render Environment page](https://dashboard.render.com/web/srv-dchcivdg1s2s73c22s60/env) and reveal `RELAY_OPERATOR_PASSWORD` to sign in. Render generated this secret; it is absent from the repository, source ZIP and these documents. The connector returns environment variable names only, so authenticated cloud browser verification was not performed by retrieving a password through that tool.

## Verified results

The local suite passed **195 tests**, and the prior nine HTTPS browser checks passed against an isolated local database. The deployed start command also passed its seven grouped real-Postgres checks: schema/presets, capture/audit/duplicate recovery, stale-version rejection, atomic rollback, concurrent duplicate insertion, concurrent writer version checks, and authenticated webhook complete-call auto-save with repeated-delivery deduplication. The fixture schema was removed afterwards. No real call was made by verification.

The live endpoints returned `/health` **200**, `/login` **200**, `/` and `/voice-test` **303 to sign-in**, and `/api/leads` **401**. This verifies availability and the anonymous access boundary. It does not claim an authenticated cloud browser session or user-operated audio test passed.

## Limits and voice

The free database expires **15 January 2027 at 22:54 IST**, according to Render's live resource metadata. Export useful data before then. Free web services sleep after inactivity. No automatic paid upgrade is configured. Hosting does not make Vapi usage free.

Cloud voice is now connected through an encrypted runtime handoff. The saved assistant's receiver was changed to `https://relay-workspace-ttxe.onrender.com/vapi/webhook` and read back, using its existing bearer credential. Deployment `dep-dchct3ou01pc738o9i9g` is live on source commit `eea94fb2664519ba7922b3b33907b5ed7163179f`. The prompt, model, voice, transcriber and transcript settings were preserved. Seven live authentication/validation checks passed without creating a call or enquiry. See [the connection workflow](CLOUD-VOICE.md).

A fresh user-operated microphone test remains required to verify actual cloud audio and contact capture. No synthetic report has been presented as a real customer call. The local nine enquiries and two call records were preserved and were not uploaded as source or migrated into the cloud database. New voice reports go to the cloud; the existing demo loader remains available for fictional examples.

See [hosting setup](HOSTING.md), [Render free limits](https://render.com/docs/free) and [deployment status](https://dashboard.render.com/web/srv-dchcivdg1s2s73c22s60).
