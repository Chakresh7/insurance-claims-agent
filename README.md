# Insurance Claims Agent

A multi-agent system that reviews hospitalization insurance claims. It reads each claim's PDFs, checks the documents and the policy, screens for duplicates, and writes a structured assessment for a human adjuster to approve.

The agents never approve or reject a claim. Every assessment sets `human_approval_required: true`.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                          FastAPI  (api/app.py)                       │
│   POST /claims     GET /claims/{id}     POST /claims/{id}/documents   │
│                              POST /claims/{id}/assessment            │
└───────────────┬───────────────────────────────────┬──────────────────┘
                │ PDF upload                        │ run assessment
                ▼                                   ▼
┌───────────────────────────────┐   ┌──────────────────────────────────┐
│  Document ingestion           │   │  Agent pipeline (OpenAI Agents)  │
│  pypdf  →  text               │   │                                  │
│  extraction agent  →  JSON    │   │  Intake ─► Document ─► Policy    │
│  validated with Pydantic      │   │               │          │       │
└───────────────┬───────────────┘   │               ▼          ▼       │
                │                   │            Fraud  ◄────┘         │
                ▼                   │               │                  │
┌───────────────────────────────┐   │               ▼                  │
│  Object storage               │   │          Resolution ─► Assessment│
│  Neon Object Storage (S3 API) │   └───────────────┬──────────────────┘
└───────────────────────────────┘                   │ reads via tools
                                                    ▼
                                  ┌──────────────────────────────────┐
                                  │  Neon Postgres                   │
                                  │  SQLModel · SQLAlchemy (async)   │
                                  │  policies · claims · documents   │
                                  │  claim_events                    │
                                  └──────────────────────────────────┘
```

---

## Tech stack

| Layer | Technology | Used for |
|---|---|---|
| Language | Python 3.14 | Everything |
| Agents | OpenAI Agents SDK (`openai-agents`) | Five cooperating agents, handoffs, structured output |
| Model | `gpt-4.1-mini` | Agent reasoning and field extraction |
| API | FastAPI, Uvicorn | Four HTTP endpoints, interactive docs at `/docs` |
| Validation | Pydantic v2 | Request, document and assessment schemas |
| Database | Neon Postgres | Policies, claims, documents, audit events |
| ORM | SQLModel, SQLAlchemy 2 (async), asyncpg | Models and async queries |
| Migrations | Alembic | Schema versions, applied with `alembic upgrade head` |
| File storage | Neon Object Storage (S3-compatible), boto3 | Stores uploaded PDFs |
| PDF parsing | pypdf | Reads each PDF's text layer |
| Testing | pytest, httpx | API and document tests, with storage and the model stubbed |

---

## How a claim moves through the system

1. **Create the claim** with `POST /claims`. The policy must already exist.
2. **Upload each document** with `POST /claims/{id}/documents`. The PDF is checked, its text is read, the file is stored, and an agent converts the text into validated fields. The document is saved with one of these statuses:
   - `extracted`: the fields are ready for the agents.
   - `needs_ocr`: the PDF has no text layer, so it's a scan.
   - `extraction_failed`: the model's output didn't validate. The error is stored with the document.
3. **Run the assessment** with `POST /claims/{id}/assessment`. Intake routes the claim to a specialist. The specialists call their tools, hand off to the next agent, and Resolution writes the final assessment.

The agents see only `extracted` documents. A document that is merely uploaded counts as missing.

### Agents

| Agent | Tools | Hands off to |
|---|---|---|
| Claim Intake | none | Document, Policy or Fraud |
| Document Verification | `fetch_claim_documents`, `validate_claim_documents` | Policy or Resolution |
| Policy Validation | `lookup_policy`, `calculate_eligible_amount` | Fraud or Resolution |
| Fraud Detection | `check_duplicate_claims`, `calculate_risk_indicators` | Resolution |
| Claims Resolution | none | Produces the structured assessment |

If a specialist ends its turn with plain text instead of a handoff, the pipeline passes the conversation to Resolution so the run still produces a valid assessment.

---

## Project structure

```
api/              FastAPI app (endpoints)
claim_agent/      Agents, tools, extraction and the assessment pipeline
database/         Models, async engine, seed data
migrations/       Alembic environment and versions
schemas/          Pydantic models for the API and the assessment
storage/          Object storage client (Neon, S3 API)
tests/            pytest suite
main.py           Runs one assessment from the command line
```

---

## Getting started

**Requirements:** Python 3.14, a Neon project with a Postgres database and an Object Storage bucket, and an OpenAI API key.

```bash
python -m venv env
env\Scripts\activate          # Windows
# source env/bin/activate     # macOS / Linux

pip install -r requirements-dev.txt
```

### Configure `.env`

Create a `.env` file in the project root. It is ignored by git and must never be committed.

```
OPENAI_API_KEY=...
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST/DBNAME?ssl=require

NEON_BUCKET=your-bucket-name
AWS_ENDPOINT_URL_S3=https://your-branch-endpoint.storage.neon.tech
AWS_REGION=us-east-2
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
```

The storage values come from the Neon console under **Connect → Storage**. Create the bucket there too, with private access.

### Set up the database

```bash
alembic upgrade head
python -m database.seed
```

The seed loads one policy and a sample claim, `CLM-2026-1042`, so the agents have data to work with.

### Run it

```bash
uvicorn api.app:app --reload
```

Open http://127.0.0.1:8000/docs to try the endpoints.

To run one assessment from the command line:

```bash
python main.py
```

### Run the tests

```bash
pytest
```

The tests use a temporary SQLite database. They stub out object storage and the model, so they don't need credentials or cost anything.

---

## Example: upload a bill

```bash
curl -X POST "http://127.0.0.1:8000/claims/CLM-2026-1042/documents" \
  -F "document_type=hospital_bill" \
  -F "file=@hospital_bill.pdf;type=application/pdf"
```

Supported `document_type` values: `hospital_bill`, `discharge_summary`, `medical_prescription`.

---

## Current limitations

- **No authentication.** Anyone who can reach the API can read claims and PDFs. Add auth before deploying.
- **Assessments aren't saved.** Results are returned to the caller and not stored, and nothing yet records adjuster approval.
- **No OCR.** Scanned PDFs are marked `needs_ocr` and stop there.
- **Fraud rules are basic.** Two checks: a date mismatch and an exact duplicate match.
- **Extracted text is stored in the database.** It can contain personal health information, so access and retention need a policy.
- **Sample data is placeholder.** The historical policy `POL-20001` and the storage paths in the seed are not real records.

---

## Status

The core pipeline runs end to end on the sample claim through `main.py`, and PDF uploads store to Neon Object Storage and save to Postgres. The test suite runs against stubs. Still to do: a full assessment through the API, and checking extraction accuracy on real documents.
