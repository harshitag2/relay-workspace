# HTTPS deployment

`run_hosted.py` serves the operator workspace and authenticated Vapi receiver in one process, backed by one persistent SQLite database. It binds `0.0.0.0:$PORT`, uses one worker and trusts the reverse proxy addresses configured through `FORWARDED_ALLOW_IPS`. The original loopback entry points remain available for local use.

## Render plan

The checked-in `render.yaml` defines a new Singapore web service on the smallest paid compute plan (`0.5c-512mb`, 512 MB) and a 1 GB disk mounted at `/var/data`. Base pricing checked on 16 December 2026 is $7/month compute plus $0.25/month storage, before tax, extra usage, workspace charges or Vapi costs. No domain purchase is required. The free compute plan cannot attach a persistent disk. Disk-backed services have a short interruption during deployment and cannot scale across instances.

The Blueprint generates independent workspace and session secrets. It does not copy local credentials, customer records, call transcripts or the local SQLite database. A fresh cloud workspace starts empty; the existing demo loader can populate fictional examples after sign-in. Local data stays local. Do not commit a database as a migration method.

Deployment steps:

1. Confirm the target Render workspace and the reviewed paid plan before applying it. Connect Render's Git Deployment Credentials to the private GitHub repository if requested.
2. Push the source and `render.yaml`; validate the current schema and plan the Blueprint. Render CLI validation, when available, is `render blueprints validate render.yaml`. A schema check does not establish that account limits, payment details or Git permissions permit provisioning.
3. Apply the reviewed plan. Follow the specific deployment until `live`; then check `/health`, anonymous rejection, sign-in and capture/reload behavior. A successful plan or queued build is not a live deployment.
4. Find `RELAY_OPERATOR_PASSWORD` on the service's Render **Environment** page and use it on `/login`. Keep this password private. Rotate it in Render to invalidate existing sessions. `/login` also offers sign out; the browser cookie expires after twelve hours.

The Render-provided `RENDER_EXTERNAL_URL` supplies the canonical HTTPS origin. For a custom domain, set `RELAY_PUBLIC_URL` to the exact HTTPS origin and update provider origin restrictions. Unexpected hosts are rejected. Do not disable these checks to fix proxy configuration.

## Voice cutover after the web deployment

Voice controls remain disabled until the cloud runtime has `VAPI_API_KEY` and `VAPI_ASSISTANT_ID`. Enter secrets directly in Render's Environment page, then deploy those changes. Never put a private key in client code, a repository or a chat message.

Set a fresh `VAPI_WEBHOOK_SECRET` of at least 32 characters. In Vapi, configure the saved assistant's authenticated server URL as `https://YOUR-HOST/vapi/webhook`, using a custom bearer credential with exactly that secret. Verify both unauthorized rejection and an authenticated diagnostic event before testing real audio. Changing the assistant's receiver moves future reports to the cloud database; it does not import old local reports. Keep the local receiver until the cloud configuration has been read back and verified.

The hosted receiver bypasses the operator login but always enforces its own bearer authentication, assistant whitelist and payload limits. It shares the operator's disk and preserves complete-call auto-save and duplicate handling. `/voice-test` requires operator sign-in and starts no microphone or call on page load. Outbound dialing remains disabled by default.

## Security and limits

This is a single-owner workspace password, not multi-user identity, roles or tenant isolation. All workspace routes, source assets, exports and voice-session creation require a valid signed session. Cookies use Secure, HttpOnly, SameSite Strict and the `__Host-` prefix. Exact-origin checks protect writes; passwords are never reflected in errors. Login attempts are limited globally per process, and request bodies are bounded. Only health, the login page/assets and the separately authenticated webhook are public. Serve it only behind HTTPS.

Treat disk snapshots as a recovery mechanism, and arrange an independent database backup before using real customer data. Do not increase worker or instance counts without changing the storage design. This deployment does not add automatic outreach, phone credit, a carrier number or provider billing authorization.

## Verification

The backend suite has 190 passing tests, including 14 hosted cases. Nine additional browser checks use real local HTTPS, an isolated database and fixture-only credentials: sign-in and failure feedback, secure cookie behavior, protected capture, foreign-origin rejection, disabled unconfigured voice, saved-record survival across process restart, sign out and mobile layout. No real provider call is placed. Reports are under `docs/screenshots/v4/hosted/` and `hosted-backend.xml`.

These local checks do not establish that a Render deployment is live. Record its actual service/deploy URL and verification outcome separately after provisioning.

References: [Render pricing](https://render.com/pricing), [persistent disks](https://render.com/docs/disks), [Blueprint specification](https://render.com/docs/blueprint-spec), [deployment behavior](https://render.com/docs/deploys).
