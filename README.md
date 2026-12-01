<div align="center">

# Insurance Claims Agent

**Multi-agent hospitalization claim review: reads the PDFs, checks the policy, screens for duplicates, and writes an assessment for a human adjuster to approve.**

<br>

![Python](https://img.shields.io/badge/Python-3.14-111111?style=for-the-badge&logo=python&logoColor=FFD02F)
![FastAPI](https://img.shields.io/badge/FastAPI-111111?style=for-the-badge&logo=fastapi&logoColor=FFD02F)
![OpenAI](https://img.shields.io/badge/OpenAI%20Agents%20SDK-111111?style=for-the-badge&logo=openai&logoColor=FFD02F)
![Postgres](https://img.shields.io/badge/Neon%20Postgres-111111?style=for-the-badge&logo=postgresql&logoColor=FFD02F)
![Pydantic](https://img.shields.io/badge/Pydantic%20v2-111111?style=for-the-badge&logo=pydantic&logoColor=FFD02F)
![pytest](https://img.shields.io/badge/pytest-111111?style=for-the-badge&logo=pytest&logoColor=FFD02F)

</div>

---

## Overview

The agents assist with claim review. They never approve or reject a claim. Every assessment sets `human_approval_required: true`, so a person makes the final decision.

What the system does:

- Accepts a claim and its supporting PDFs through an HTTP API.
- Reads each PDF's text and converts it into validated JSON fields.
- Runs five cooperating agents over the claim and writes a structured assessment.

---

## Architecture

![Architecture](assets/architecture.svg)

---

## Tech stack

| Layer | Technology | Purpose |
|---|---|---|
| Language | Python 3.14 | All application code |
| Agents | OpenAI Agents SDK | Five agents, handoffs, structured output |
| Model | `gpt-4.1-mini` | Agent reasoning and field extraction |
| API | FastAPI, Uvicorn | Four endpoints, interactive docs at `/docs` |
| Validation | Pydantic v2 | Request, document and assessment schemas |
| Database | Neon Postgres | Policies, claims, documents, audit events |
| ORM | SQLModel, SQLAlchemy 2 (async), asyncpg | Models and async queries |
| Migrations | Alembic | Versioned schema changes |
| File storage | Neon Object Storage (S3 API), boto3 | Stores uploaded PDFs |
| PDF parsing | pypdf | Extracts each PDF's text layer |
| Testing | pytest, httpx | API and document tests with stubs |

---

## The agents

| Agent | Tools | Hands off to |
|---|---|---|
| **Claim Intake** | none | Document, Policy or Fraud |
| **Document Verification** | `fetch_claim_documents`, `validate_claim_documents` | Policy or Resolution |
| **Policy Validation** | `lookup_policy`, `calculate_eligible_amount` | Fraud or Resolution |
| **Fraud Detection** | `check_duplicate_claims`, `calculate_risk_indicators` | Resolution |
| **Claims Resolution** | none | Writes the structured assessment |

If a specialist ends its turn with plain text instead of a handoff, the pipeline passes the conversation to Resolution, so the run still produces a valid assessment.

---

## How a claim moves through the system

1. **Create the claim** with `POST /claims`. The policy must already exist.
2. **Upload each document** with `POST /claims/{id}/documents`. The PDF is checked, its text is read, the file is stored, and an extraction agent converts the text into validated fields. The document is saved with one of three statuses:
   - `extracted`: fields are ready for the agents.
   - `needs_ocr`: the PDF has no text layer, so it's a scan.
   - `extraction_failed`: the model's output didn't validate. The reason is stored with the document.
3. **Run the assessment** with `POST /claims/{id}/assessment`. Intake routes the claim, the specialists call their tools and hand off, and Resolution writes the result.

The agents use only `extracted` documents. A document that has merely been uploaded counts as missing.

---

## API endpoints

| Method | Path | What it does |
|---|---|---|
| `POST` | `/claims` | Create a claim |
| `GET` | `/claims/{claim_id}` | Read a claim and its documents |
| `POST` | `/claims/{claim_id}/documents` | Upload a PDF and extract its fields |
| `POST` | `/claims/{claim_id}/assessment` | Run the agent assessment |

Supported `document_type` values: `hospital_bill`, `discharge_summary`, `medical_prescription`.

---

## Project structure

```
api/            FastAPI app and endpoints
claim_agent/    Agents, tools, extraction and the assessment pipeline
database/       Models, async engine and seed data
migrations/     Alembic environment and versions
schemas/        Pydantic models for the API and assessments
storage/        Object storage client (Neon, S3 API)
assets/         Architecture diagram
tests/          pytest suite
main.py         Runs one assessment from the command line
```

---

## Getting started

**You need:** Python 3.14, a Neon project with a Postgres database and an Object Storage bucket, and an OpenAI API key.

```bash
python -m venv env
env\Scripts\activate            # Windows
# source env/bin/activate       # macOS / Linux

pip install -r requirements-dev.txt
```

### 1. Configure `.env`

Create a `.env` file in the project root. Git ignores it, and it must never be committed.

```ini
OPENAI_API_KEY=...
DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST/DBNAME

NEON_BUCKET=your-bucket-name
AWS_ENDPOINT_URL_S3=https://your-branch-endpoint.storage.neon.tech
AWS_REGION=us-east-2
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
```

The storage values come from the Neon console under **Connect → Storage**. Create the bucket there with private access.

### 2. Set up the database

```bash
alembic upgrade head
python -m database.seed
```

The seed loads one policy and a sample claim, `CLM-2026-1042`.

### 3. Run it

```bash
uvicorn api.app:app --reload
```

Open http://127.0.0.1:8000/docs to try the endpoints. To run one assessment from the command line:

```bash
python main.py
```

### 4. Run the tests

```bash
pytest
```

The tests use a temporary SQLite database and stub out object storage and the model, so they need no credentials and cost nothing.

---

## Example: upload a bill

```bash
curl -X POST "http://127.0.0.1:8000/claims/CLM-2026-1042/documents" \
  -F "document_type=hospital_bill" \
  -F "file=@hospital_bill.pdf;type=application/pdf"
```

---

## Current limitations

- **No authentication.** Anyone who can reach the API can read claims and PDFs. Add auth before deploying.
- **Assessments aren't saved**, and nothing records adjuster approval yet.
- **No OCR.** Scanned PDFs stop at `needs_ocr`.
- **Basic fraud rules.** Two checks: a date mismatch and an exact duplicate match.
- **Extracted text is stored in the database.** It can contain personal health information, so access and retention need a policy.
- **Seed data is placeholder.** The historical policy `POL-20001` and the storage paths are not real records.

---

## Status

The core pipeline runs end to end on the sample claim through `main.py`. PDF uploads are stored in Neon Object Storage and saved to Postgres. The test suite runs against stubs.

Still to do: a full assessment through the API, and checking extraction accuracy on real documents.
