# TrustCircle

TrustCircle is a community-powered scam intelligence platform. The implementation provides authenticated report intake and an evidence-backed, deterministic investigation flow.

## Current scope

- Register and authenticate users with bearer JWTs.
- Submit text or URL reports and retrieve personal report history.
- Redact common PII before report text is stored.
- Extract URLs, domains, email addresses, phone numbers, and UPI IDs.
- Store phone, email, and UPI indicators as keyed HMAC digests.
- Run explainable urgency, credential/payment request, suspicious URL, and duplicate checks.
- Link reports into provisional campaign candidates using exact fingerprints, shared indicators, and token similarity.
- Keep PostgreSQL as the source of truth; SQLite can be used for a quick local run.
- Process investigations and search indexing through a transactional outbox and Celery workers, with idempotency and retry handling.
- Search sanitized report text, findings, domains, status, and dates through Elasticsearch while PostgreSQL remains authoritative.
- Check extracted domains through a configurable mock or URLhaus threat intelligence provider, with caching and partial-result handling.
- Optionally classify redacted messages using structured AI output; deterministic findings remain the assessment basis.
- Optionally generate semantic message embeddings and use pgvector cosine search for campaign candidates.

Reports are assessed as `insufficient_evidence` or `suspicious`; the system does not declare that a communication is definitively fraudulent. Original unredacted report text is not retained in this first version.

## Run locally

1. Create a virtual environment and install the project:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -e .
   Copy-Item .env.example .env
   ```

2. Set `JWT_SECRET` and `INDICATOR_HMAC_KEY` in `.env` to different random secrets. For the full local stack, start PostgreSQL, Redis, and Elasticsearch with `docker compose up -d db redis elasticsearch`. SQLite can replace PostgreSQL for a quick local run by setting `DATABASE_URL=sqlite:///./trustcircle.db`; Redis and Elasticsearch are still needed for asynchronous processing and search. Threat intelligence defaults to the local mock provider.

   To enable URLhaus, set `THREAT_INTEL_PROVIDER=urlhaus` and `URLHAUS_AUTH_KEY` in `.env`. The community API requires an Auth-Key; its host lookup covers malware distribution intelligence, so a no-match does not mean a domain is safe. See the [URLhaus API documentation](https://urlhaus-api.abuse.ch/) for account and API details.

3. Create the schema and start the API:

   ```powershell
   alembic upgrade head
   uvicorn app.main:app --reload
   ```

4. In another terminal, start the Celery worker and beat scheduler for local Windows development:

   ```powershell
   celery -A app.celery_app:celery_app worker --pool=solo --beat --loglevel=info
   ```

The Elasticsearch service in Compose has security disabled for local development. For a secured remote cluster, set `ELASTICSEARCH_URL` and `ELASTICSEARCH_API_KEY` in `.env`.

Interactive API documentation is at `http://127.0.0.1:8000/docs`.

## Next.js frontend

The Next.js App Router application lives in `web/` and uses Node.js 20.9 or newer. Start the API and its supporting services as above, then in a separate PowerShell terminal:

```powershell
cd web
npm install
Copy-Item .env.local.example .env.local
npm run dev
```

Open `http://localhost:3000`. The frontend talks to `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000/api/v1`). If you host the frontend on another local origin, add it to the comma-separated `FRONTEND_ORIGINS` setting in the backend `.env`, then restart the API. The first frontend slice includes account creation/sign-in, report submission and history, campaign candidate detail, and community corroboration.

## API overview

- `POST /api/v1/auth/register` — create an account
- `POST /api/v1/auth/login` — receive a bearer token
- `GET /api/v1/auth/me` — inspect the authenticated account
- `POST /api/v1/reports` — submit a message or URL for investigation
- `GET /api/v1/reports` — list the authenticated user's reports
- `GET /api/v1/reports/{report_id}` — retrieve a report and its findings
- `GET /api/v1/search/reports?q=...` — search your indexed reports; optional `status`, `created_from`, and `created_to` filters
- `GET /api/v1/campaigns` — list candidate campaigns containing one of your reports
- `GET /api/v1/campaigns/{campaign_id}` — review sanitized reports and link evidence for a candidate
- `POST /api/v1/campaigns/{campaign_id}/corroborations` — corroborate a candidate once per account
- `POST /api/v1/reports/{report_id}/feedback` — flag your own report as a possible false positive
- `GET /api/v1/moderation/campaigns` — moderator review queue
- `POST /api/v1/moderation/campaigns/{campaign_id}/decision` — review whether reports are related (this is not a fraud verdict)
- `GET /api/v1/moderation/feedback` — false positive review queue
- `POST /api/v1/moderation/feedback/{feedback_id}/decision` — acknowledge or dismiss feedback
- `POST /api/v1/moderation/reports/{report_id}/assessment` — correct an assessment with an audit record
- `GET /api/v1/admin/outbox/dead-letters` — inspect events that exhausted dispatch attempts
- `POST /api/v1/admin/outbox/{event_id}/requeue` — retry a dead-lettered event or failed report
- `GET /health` — liveness check

Report submission accepts `report_type` (`message` or `url`), `source`, and `content`, and returns `202 Accepted` with status `processing`. PII redaction and safe indicator preparation happen before persistence; the report and outbox event are committed together. A beat dispatcher publishes events to Redis, and workers perform analysis, threat intelligence lookup, and campaign correlation. Send an `Idempotency-Key` header to make client retries return the original report. Worker processing is idempotent and database errors retry with exponential backoff. Provider timeouts, errors, and unconfigured credentials are stored as partial results and do not fail the report. Outbox dispatch failures are retained as dead letters for admin inspection and requeue.

After analysis completes, a second outbox event indexes the sanitized report in Elasticsearch. Indexing failures retry independently and do not roll back the PostgreSQL report. Search results are hydrated and ownership-checked against PostgreSQL; search returns `503` while Elasticsearch is unavailable.

Threat intelligence matches are shown with provider, status, timestamp, and cache state on the report response. `not_listed` is only a provider lookup result and is not evidence that a domain is safe; URLhaus primarily tracks malware distribution.

Semantic embeddings are disabled by default. To enable them, set `EMBEDDING_PROVIDER=openai` and `OPENAI_API_KEY` in `.env`. The worker embeds only redacted report text using `OPENAI_EMBEDDING_MODEL` (default `text-embedding-3-small`). PostgreSQL stores 1,536-dimensional vectors in pgvector and uses an HNSW cosine index; SQLite stores JSON vectors and compares a bounded recent set locally. Campaign links record cosine similarity above the configured threshold (`EMBEDDING_SIMILARITY_THRESHOLD`, default `0.82`); this is a candidate-link heuristic, not a probability or verdict. Provider/model, normalization version, and embedding status are returned with each report. Only reports processed after embeddings are enabled receive vectors in this implementation; older reports must be resubmitted to participate in semantic matching.

AI classification is disabled by default. To enable it, set `AI_PROVIDER=openai`, `OPENAI_API_KEY`, and `OPENAI_MODEL`. Only redacted report text is sent for classification, and Responses API storage is disabled for the request. The schema-validated result stores category, tactics, explanation, exact-quote evidence, provider/model, prompt version, and processing status. Invalid or unavailable AI output is recorded without failing report analysis. AI output is supporting context only and does not alter the deterministic assessment.

Campaign links are provisional. Their score is a heuristic for ordering evidence, not a fraud probability. Message similarity uses token Jaccard similarity over sanitized text with a 0.68 threshold and a minimum shared-token count. Links record the similarity score, shared indicator types, and algorithm version; report/campaign views omit reporter identity and retain only sanitized content.

Community corroboration is stored once per authenticated account per campaign and is displayed as an unverified account count; it does not change the campaign score or assessment. Registration always creates a regular user. To grant moderation or admin access in a development database, an operator must update the account role directly, for example:

```sql
UPDATE users SET role = 'moderator' WHERE email = 'reviewer@example.com';
```

Moderator campaign decisions, feedback reviews, and assessment corrections are recorded in `moderation_actions` with the actor, prior/new state, timestamp, and optional note.
