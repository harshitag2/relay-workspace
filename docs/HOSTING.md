# HTTPS deployment

`run_hosted.py` serves the operator workspace and authenticated Vapi receiver in one process, sharing a Postgres database selected by `DATABASE_URL` or a local SQLite database selected by `RELAY_DB`. It binds `0.0.0.0:$PORT`, uses one worker and trusts the reverse proxy addresses configured through `FORWARDED_ALLOW_IPS`. The original loopback entry points remain available for local use.

## Render plan

The checked-in `render.yaml` defines one new Singapore **free** web service and one **free** Postgres database. Neither resource uses a paid compute plan or persistent disk. No domain purchase or workspace upgrade is requested. Postgres keeps enquiries when the web server restarts, instead of losing them on Render's ephemeral local filesystem.

These are demo resources with material limits: the web service sleeps after 15 idle minutes and can take about a minute to wake. The free database expires after **30 days**, becomes inaccessible, and is deleted after a further 14-day grace period unless upgraded. No automatic paid upgrade is configured. Free databases have no provider backups: export needed data before expiry. Monthly free hours are shared with other free web services in the same workspace. Included build/bandwidth limits still apply; existing billing settings can affect overages. No payment method or increased spending limit is added by this deployment. Vapi voice usage is a separate provider cost and is not made free by hosting.

The Blueprint generates independent workspace and session secrets. It does not copy local credentials, customer records, call transcripts or the local SQLite database. A fresh cloud workspace starts empty; the existing demo loader can populate fictional examples after sign-in. Local data stays local. Do not commit a database as a migration method.

Deployment steps:

1. Use the intended Render workspace and the reviewed **free** plans. Connect Render's Git Deployment Credentials to the private GitHub repository if requested.
2. Push the source and `render.yaml`; validate the current schema and plan the Blueprint. Render CLI validation, when available, is `render blueprints validate render.yaml`. A schema check does not establish that account limits, payment details or Git permissions permit provisioning.
3. Apply the reviewed plan. Follow the specific deployment until `live`; then check `/health`, anonymous rejection, sign-in and capture/reload behavior. A successful plan or queued build is not a live deployment.
4. Find `RELAY_OPERATOR_PASSWORD` on the service's Render **Environment** page and use it on `/login`. Keep this password private. Rotate it in Render to invalidate existing sessions. `/login` also offers sign out; the browser cookie expires after twelve hours.

The Render-provided `RENDER_EXTERNAL_URL` supplies the canonical HTTPS origin. For a custom domain, set `RELAY_PUBLIC_URL` to the exact HTTPS origin and update provider origin restrictions. Unexpected hosts are rejected. Do not disable these checks to fix proxy configuration.

## Voice cutover after the web deployment

The live service has since completed the [encrypted cloud voice connection](CLOUD-VOICE.md). The steps below remain available for manual setup or recovery; do not overwrite a working connection unnecessarily.

Voice controls remain disabled until the cloud runtime has `VAPI_API_KEY` and `VAPI_ASSISTANT_ID`. Enter secrets directly in Render's Environment page, then deploy those changes. Never put a private key in client code, a repository or a chat message.

Set a fresh `VAPI_WEBHOOK_SECRET` of at least 32 characters. In Vapi, configure the saved assistant's authenticated server URL as `https://YOUR-HOST/vapi/webhook`, using a custom bearer credential with exactly that secret. Verify both unauthorized rejection and an authenticated diagnostic event before testing real audio. Changing the assistant's receiver moves future reports to the cloud database; it does not import old local reports. Keep the local receiver until the cloud configuration has been read back and verified.

The hosted receiver bypasses the operator login but always enforces its own bearer authentication, assistant whitelist and payload limits. It shares the operator's Postgres database and preserves complete-call auto-save and duplicate handling. `/voice-test` requires operator sign-in and starts no microphone or call on page load. Outbound dialing remains disabled by default. A sleeping free web service can delay webhook delivery; check the final report rather than assuming successful delivery.

## Security and limits

This is a single-owner workspace password, not multi-user identity, roles or tenant isolation. All workspace routes, source assets, exports and voice-session creation require a valid signed session. Cookies use Secure, HttpOnly, SameSite Strict and the `__Host-` prefix. Exact-origin checks protect writes; passwords are never reflected in errors. Login attempts are limited globally per process, and request bodies are bounded. Only health, the login page/assets and the separately authenticated webhook are public. Serve it only behind HTTPS.

Export records before the free database expires. This is a submission/demo deployment, not an always-on production service. Postgres connections require TLS, parameterize all values, recover duplicate inserts with savepoints, and use transaction-scoped advisory locks where the SQLite implementation uses writer transactions. The repository's existing bounded read and review behavior remains the same. This deployment does not add automatic outreach, phone credit, a carrier number or provider billing authorization.

## Verification

The backend suite includes the existing 190 cases plus Postgres adapter checks. Nine browser checks use real local HTTPS, an isolated database and fixture-only credentials: sign-in and failure feedback, secure cookie behavior, protected capture, foreign-origin rejection, disabled unconfigured voice, saved-record survival across process restart, sign out and mobile layout. No real provider call is placed. Reports are under `docs/screenshots/v4/hosted/` and `hosted-backend.xml`.

Before the hosted server starts, `scripts/check_postgres.py` tests the actual cloud database in a unique, disposable schema: schema setup, preset idempotency, capture/audit, duplicate conflict recovery, stale versions, atomic rollback, concurrent duplicate inserts, concurrent updates, and authenticated complete-call auto-save with duplicate webhook delivery. Only fixture records are used. The schema is removed afterwards, and a failure stops startup without printing connection credentials. Local mocks do not stand in for this real-database check.

These local checks do not establish that a Render deployment is live. Record its actual service/deploy URL and verification outcome separately after provisioning.

References: [Render free limits](https://render.com/docs/free), [Postgres connections](https://render.com/docs/postgresql-creating-connecting), [Blueprint specification](https://render.com/docs/blueprint-spec), [deployment behavior](https://render.com/docs/deploys).
