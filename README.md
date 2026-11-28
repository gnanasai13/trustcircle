# TrustCircle

<p align="center">
  <strong>Community-powered scam intelligence</strong><br/>
  Investigate suspicious messages, connect related reports, and make emerging scam patterns easier to understand.
</p>

<p align="center">
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+"/></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white" alt="FastAPI"/></a>
  <a href="https://www.postgresql.org/"><img src="https://img.shields.io/badge/PostgreSQL-Primary%20DB-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"/></a>
  <a href="https://redis.io/"><img src="https://img.shields.io/badge/Redis-Queue%20%26%20Cache-DC382D?logo=redis&logoColor=white" alt="Redis"/></a>
  <a href="https://docs.celeryq.dev/"><img src="https://img.shields.io/badge/Celery-Workers-37814A?logo=celery&logoColor=white" alt="Celery"/></a>
  <a href="https://www.elastic.co/elasticsearch"><img src="https://img.shields.io/badge/Elasticsearch-Search-005571?logo=elasticsearch&logoColor=white" alt="Elasticsearch"/></a>
  <a href="https://nextjs.org/"><img src="https://img.shields.io/badge/Next.js-Web%20UI-000000?logo=nextdotjs&logoColor=white" alt="Next.js"/></a>
</p>

---

## The problem

Scam messages rarely arrive in exactly the same form. One person may receive a fake bank KYC alert, another a payment-demand message, and someone else a suspicious job offer. Looked at individually, these reports can appear unrelated. Shared domains, identifiers, and message patterns can reveal that they may be connected.

**TrustCircle explores that problem by moving beyond one-message-at-a-time detection.** It accepts suspicious communications, extracts privacy-preserving indicators, evaluates evidence, and links related reports into provisional campaign candidates for review.

The project is designed as a backend-focused portfolio application around asynchronous workflows, data correlation, search, privacy, and failure handling.

## What it does

| Capability | Implementation |
|---|---|
| Report intake | Authenticated submission of message and URL reports, with report history |
| Privacy-aware preprocessing | Redacts common PII, normalizes URLs, and creates keyed HMAC digests for phone, email, and UPI identifiers |
| Explainable detection | Deterministic checks for urgency, sensitive-information requests, impersonation signals, suspicious URL patterns, and duplicate reports |
| Campaign candidate discovery | Connects reports through exact fingerprints, shared indicators, token similarity, and AI-generated semantic embeddings |
| Threat intelligence | Configurable mock provider or URLhaus domain lookups, with cached results and partial-failure handling |
| Search | Elasticsearch indexing and filtered search over sanitized report data |
| Community feedback | Per-account campaign corroboration and false-positive feedback |
| Moderation | Review candidate relationships, review feedback, and correct report assessments with an audit record |
| AI-powered analysis | OpenAI-based message classification and semantic embeddings enrich report analysis and help connect semantically related reports |

### A typical investigation

1. A signed-in user submits a suspicious message or URL.
2. TrustCircle redacts common sensitive values, normalizes the content, and extracts indicators.
3. The API commits the sanitized report and an outbox event in the same database transaction.
4. Background workers run deterministic checks, query the configured threat-intelligence provider, classify the sanitized message with OpenAI, and generate semantic embeddings for campaign correlation when the corresponding providers are configured.
5. The correlation engine finds candidate relationships with earlier reports and records the evidence behind each link.
6. A second outbox event schedules Elasticsearch indexing. The user can review the report and any candidate campaigns in the web interface.

## Architecture

TrustCircle uses a **modular FastAPI application with separate Celery worker processes**. It is not presented as a fleet of independently deployed microservices.

~~~mermaid
flowchart TB
    USER[User] --> WEB[Next.js frontend]
    WEB --> API[FastAPI application]

    API --> AUTH[JWT authentication]
    API --> INTAKE[Report intake]
    INTAKE --> PREP[PII redaction and indicator extraction]
    PREP --> TX[(PostgreSQL transaction)]
    TX --> REPORT[Sanitized report]
    TX --> OUTBOX[(Transactional outbox)]

    BEAT[Celery Beat] --> DISPATCH[Outbox dispatcher]
    OUTBOX --> DISPATCH
    DISPATCH --> REDIS[(Redis broker)]
    REDIS --> WORKER[Celery workers]

    WORKER --> RULES[Deterministic analysis]
    WORKER --> INTEL[Threat intelligence]
    WORKER --> AI[OpenAI message classification]
    WORKER --> EMBED[Semantic embeddings]
    RULES --> CORR[Campaign correlation]
    INTEL --> CORR
    AI --> CORR
    EMBED --> CORR
    CORR --> DB[(PostgreSQL)]
    CORR --> INDEX_EVENT[(Search-index outbox event)]
    INDEX_EVENT --> DISPATCH
    DISPATCH --> REDIS
    REDIS --> INDEXER[Search indexing worker]
    INDEXER --> ES[(Elasticsearch)]

    API --> ES
    API --> DB
~~~

### Main components

| Component | Responsibility |
|---|---|
| FastAPI | Authentication, report APIs, campaign views, search, moderation, and admin operations |
| PostgreSQL | Authoritative storage for users, sanitized reports, indicators, campaign relationships, evidence, analysis status, and outbox events |
| Redis + Celery | Broker and background processing for report investigation, outbox dispatch, and search indexing |
| Elasticsearch | Search index for sanitized report content and associated findings |
| pgvector | Stores message embeddings in PostgreSQL and supports cosine-similarity search for related reports |
| Next.js | Sign-in, report submission/history, campaign candidate details, and community corroboration |
| OpenAI API | Powers structured scam-message classification and semantic embeddings used by the investigation and campaign-correlation pipeline |

## Backend engineering highlights

### 1. Transactional outbox and asynchronous processing

The report API does not run the full investigation inside the request. It stores the report and the report-investigation-requested event in the **same PostgreSQL transaction**. A scheduled dispatcher polls pending outbox events and publishes work to Celery.

This addresses the database-and-queue dual-write problem: a report is not committed without its corresponding work request. Dispatch uses row locking with SKIP LOCKED so concurrent dispatcher instances can claim different events. Workers check report state before processing, and database failures use bounded retries with exponential backoff. Events that exhaust dispatch attempts can be inspected and requeued by an administrator.

After investigation, a separate outbox event drives Elasticsearch indexing. Search-index failures are handled independently of the original report write.

### 2. Privacy-aware indicator extraction

Before persistence, submitted content is normalized and common sensitive patterns such as OTPs, account numbers, phone numbers, email addresses, and UPI IDs are redacted from the stored text.

- Phone, email, and UPI values are represented in correlation data using keyed HMAC digests rather than plain hashes.
- URLs are normalized to host-level indicators; query strings and fragments are discarded from the normalized URL.
- A deterministic fingerprint is generated from normalized text and extracted indicators.
- The original unredacted report text is not retained by this implementation.

Redaction is pattern-based and should not be treated as a guarantee that every possible form of personal information will be detected.

### 3. Evidence-backed campaign correlation

The correlation engine creates **provisional campaign candidates**, not definitive scam verdicts. It looks for relationships using:

- Exact normalized report fingerprints.
- Shared domains and keyed phone, email, or UPI indicators.
- Token Jaccard similarity over sanitized message text (the current threshold is 0.68, with a minimum shared-token requirement).
- Semantic similarity calculated from OpenAI-generated message embeddings.

Each relationship stores its evidence, similarity details, shared indicator types, score, and algorithm version. The score is a heuristic for organizing candidate links, **not a probability that a report is fraudulent**.

### 4. Search with PostgreSQL as the source of truth

Sanitized reports are indexed asynchronously in Elasticsearch. Search supports query text and filters such as status and date range. Search results are then loaded and ownership-checked against PostgreSQL before being returned. If Elasticsearch is unavailable, the search endpoint responds with a service-unavailable error rather than silently pretending the search succeeded.

### 5. Operational recovery and moderation

- Idempotency keys let clients retry report submission without creating a second report for the same key and content.
- Worker processing checks report state to avoid repeating completed investigations.
- Failed outbox events can be inspected and requeued through admin endpoints.
- Campaign decisions, feedback reviews, and manual assessment corrections are recorded in a moderation-action audit table.
- Community corroboration is limited to one entry per account per campaign and is displayed as unverified community context. It does not change the campaign score or assessment.

## AI-powered analysis and semantic correlation

AI was used in two parts of the investigation pipeline: structured scam-message classification and semantic message embeddings. These capabilities enrich the evidence available to the correlation engine; deterministic rules remain the basis of the report assessment.

### Structured message classification

The OpenAI Responses API classifies redacted message text into a predefined category and tactic schema. The response is validated with Pydantic. Evidence quotes must match the submitted sanitized text; unverifiable evidence causes the result to be recorded as invalid. Provider or model failures are stored as unavailable analysis and do not fail the deterministic investigation. API response storage is disabled for the request.

### Semantic message embeddings

The embedding worker uses OpenAI to generate 1,536-dimensional vectors from sanitized message text. PostgreSQL stores them through pgvector and uses cosine distance to find candidate neighbors. SQLite uses a bounded recent set for local development. Model and normalization versions are stored with the embedding metadata.

The AI outputs provide supporting context and similarity signals; they do not independently determine whether a report is fraudulent. The deterministic assessment remains explainable and separate from the model-generated classification.

## Data model

The primary entities are:

- **User** — account and role.
- **Report** — sanitized submitted content, status, assessment, fingerprint, and extracted indicators.
- **Indicator / ReportIndicator** — normalized domains and keyed identifiers linked to reports.
- **ReportToken** — tokens used for lexical similarity.
- **Campaign / CampaignMember / CampaignRelationship** — provisional groups and evidence for report-to-report links.
- **CampaignCorroboration / ReportFeedback** — community context and false-positive feedback.
- **ThreatIntelMatch / AIAnalysis / MessageEmbedding** — versioned investigation enrichment results.
- **OutboxEvent** — pending or failed asynchronous events.
- **ModerationAction** — audit history for moderator decisions and corrections.

PostgreSQL is the authoritative store. Elasticsearch is a derived search index; Redis is used for Celery messaging and related coordination, not as the system of record.

## Getting started

### Prerequisites

- Python 3.11 or newer
- Node.js 20.9 or newer
- Docker Engine and Docker Compose
- npm

### 1. Configure the backend

Create and activate a virtual environment, then install the project:

**Windows PowerShell**
~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
Copy-Item .env.example .env
~~~

**macOS / Linux**
~~~bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
~~~

Generate two different random values and set them as JWT_SECRET and INDICATOR_HMAC_KEY in .env:

~~~bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
~~~

### 2. Start supporting services

From the repository root:

~~~bash
docker compose up -d db redis elasticsearch
~~~

The Compose file starts PostgreSQL with pgvector, Redis, and Elasticsearch for local development. The API and frontend are started separately.

Apply migrations and run the API:

~~~bash
alembic upgrade head
uvicorn app.main:app --reload
~~~

In another terminal, start the Celery worker and its Beat scheduler:

~~~bash
celery -A app.celery_app:celery_app worker --pool=solo --beat --loglevel=info
~~~

The solo pool is useful for the documented Windows local-development command. For a multi-process deployment, run worker and Beat as separate processes with an appropriate worker pool.

### 3. Start the frontend

In a separate terminal:

**Windows PowerShell**
~~~powershell
cd web
npm install
Copy-Item .env.local.example .env.local
npm run dev
~~~

**macOS / Linux**
~~~bash
cd web
npm install
cp .env.local.example .env.local
npm run dev
~~~

### 4. Open the application

| Service | Local URL |
|---|---|
| Next.js application | http://localhost:3000 |
| FastAPI | http://127.0.0.1:8000 |
| Interactive API docs | http://127.0.0.1:8000/docs |
| Health check | http://127.0.0.1:8000/health |
| Elasticsearch | http://localhost:9200 |

The frontend uses NEXT_PUBLIC_API_URL, which defaults to http://127.0.0.1:8000/api/v1. If the frontend uses a different origin, add it to FRONTEND_ORIGINS in the backend environment.

## API overview

All application endpoints are under /api/v1, except the health check.

| Area | Method | Endpoint | Purpose |
|---|---|---|---|
| Auth | POST | /auth/register | Register a user |
| Auth | POST | /auth/login | Obtain a bearer token |
| Auth | GET | /auth/me | Get the current account |
| Reports | POST | /reports | Submit a message or URL report |
| Reports | GET | /reports | List the current user's reports |
| Reports | GET | /reports/{report_id} | Get a report and its findings |
| Search | GET | /search/reports?q=... | Search the current user's indexed reports |
| Campaigns | GET | /campaigns | List candidate campaigns containing the user's reports |
| Campaigns | GET | /campaigns/{campaign_id} | View sanitized campaign reports and link evidence |
| Community | POST | /campaigns/{campaign_id}/corroborations | Add one corroboration per account |
| Feedback | POST | /reports/{report_id}/feedback | Flag a report as a possible false positive |
| Moderation | GET / POST | /moderation/campaigns... | Review candidate relationships |
| Moderation | GET / POST | /moderation/feedback... | Review false-positive feedback |
| Moderation | POST | /moderation/reports/{report_id}/assessment | Correct an assessment with an audit record |
| Admin | GET / POST | /admin/outbox... | Inspect and requeue failed outbox events |
| System | GET | /health | Liveness check |

### Example: submit a report

~~~http
POST /api/v1/reports
Authorization: Bearer <access_token>
Idempotency-Key: 7e0e9f2a-unique-request-key
Content-Type: application/json

{
  "report_type": "message",
  "source": "sms",
  "content": "Your bank KYC has expired. Update immediately."
}
~~~

The endpoint returns 202 Accepted with a report in processing state. Poll GET /api/v1/reports/{report_id} to retrieve the completed investigation.

## External integrations and AI configuration

### URLhaus threat intelligence

The default provider is a local mock provider, useful for development. To query URLhaus, set:

~~~dotenv
THREAT_INTEL_PROVIDER=urlhaus
URLHAUS_AUTH_KEY=your_urlhaus_auth_key
~~~

Provider results include their source and check time. A not_listed response means the domain was not found in that provider's lookup; it does **not** mean the domain is safe. URLhaus focuses on malware-distribution URLs and is not a universal fraud reputation service.

### OpenAI message classification

~~~dotenv
AI_PROVIDER=openai
OPENAI_API_KEY=your_openai_api_key
OPENAI_MODEL=gpt-4o-mini
~~~

### OpenAI semantic embeddings

~~~dotenv
EMBEDDING_PROVIDER=openai
OPENAI_API_KEY=your_openai_api_key
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_SIMILARITY_THRESHOLD=0.82
~~~

TrustCircle uses the configured OpenAI API for message classification and embedding generation. Only sanitized message text is sent to the provider. Configure the API key and provider settings before running the worker with model-backed analysis; these calls incur external API usage.

## Configuration reference

The complete set of settings and local defaults is documented in [.env.example](.env.example). Important settings include:

| Variable | Purpose |
|---|---|
| DATABASE_URL | PostgreSQL or local SQLite connection |
| JWT_SECRET | Signing key for bearer tokens |
| INDICATOR_HMAC_KEY | Separate key for keyed indicator digests |
| CELERY_BROKER_URL | Redis broker URL |
| ELASTICSEARCH_URL | Elasticsearch endpoint |
| THREAT_INTEL_PROVIDER | mock or urlhaus |
| AI_PROVIDER | disabled or openai |
| EMBEDDING_PROVIDER | disabled or openai |

Never commit real credentials. Use different, cryptographically random values for the JWT and HMAC keys.

## Current scope and limitations

TrustCircle is a portfolio implementation and should not be treated as a production fraud authority.

- Assessments are suspicious or insufficient_evidence; the application does not declare a communication definitively fraudulent or safe.
- Campaigns are provisional relationship candidates. Similarity scores are heuristics, not fraud probabilities. Moderator review determines whether reports are related.
- Community corroboration is unverified context and does not raise the campaign score or change a report assessment.
- The current threat-intelligence integration performs domain lookups; it does not browse or actively crawl submitted URLs.
- PII redaction uses pattern-based rules and cannot guarantee removal of every sensitive value.
- Screenshot OCR, browser extensions, mobile apps, broad multilingual analysis, and additional reputation providers are not part of this implementation.
- Automated regression tests and CI are not yet included in this repository. The backend and frontend builds have been manually tested by the project author.

## Roadmap

- Add automated unit, API, worker, and PostgreSQL integration tests.
- Add a labelled synthetic dataset and evaluate detection precision, recall, and false-positive rate.
- Expand campaign correlation evaluation and improve handling of false links.
- Add screenshot intake and OCR with explicit consent and safe file handling.
- Add multilingual message analysis and additional threat-intelligence adapters.
- Add end-to-end tracing and operational dashboards for queue age, retries, and investigation latency.

## Project structure

~~~text
trustcircle/
├── app/
│   ├── api/                 # FastAPI routes and dependencies
│   ├── core/                # Settings and application configuration
│   ├── ai_classifier.py     # OpenAI structured message classification
│   ├── correlation.py       # Indicator, token, and embedding correlation
│   ├── embeddings.py        # OpenAI message embeddings
│   ├── investigation.py     # Redaction, extraction, deterministic rules
│   ├── models.py            # SQLAlchemy data model
│   ├── search_index.py      # Elasticsearch indexing and search
│   ├── tasks.py             # Celery tasks and outbox dispatcher
│   └── threat_intel.py      # Mock and URLhaus providers
├── migrations/              # Alembic migrations
├── web/                     # Next.js App Router frontend
├── .env.example
├── alembic.ini
├── docker-compose.yml
└── pyproject.toml
~~~

## Responsible use

TrustCircle is an investigation aid, not a substitute for an organization's official security team or government reporting channels. Do not use an unverified community report to accuse or identify an individual or business. For real incidents, verify through independently obtained official contact details and use the relevant reporting authority.

---

<p align="center">
  Built as a backend engineering project exploring privacy-aware data pipelines, asynchronous processing, and explainable campaign correlation.
</p>
