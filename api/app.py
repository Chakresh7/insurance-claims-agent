"""HTTP API for submitting claims, uploading their PDFs and running assessments."""

from contextlib import asynccontextmanager
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from pypdf.errors import PdfReadError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from claim_agent.extraction import extract_pdf_text, run_extraction
from claim_agent.pipeline import ClaimNotFoundError, assess_claim
from database.connections import engine, get_session
from database.models import Claim, ClaimDocument, Policy
from schemas.api import (
    DOCUMENT_FIELDS,
    AssessmentOut,
    ClaimIn,
    ClaimOut,
    DocumentOut,
)
from storage.object_store import StorageError, delete_pdf, put_pdf

MAX_PDF_BYTES = 10 * 1024 * 1024
PDF_SIGNATURE = b"%PDF-"

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    await engine.dispose()


app = FastAPI(title="Insurance Claims API", lifespan=lifespan)


def to_document_out(doc: ClaimDocument) -> DocumentOut:
    return DocumentOut(
        document_type=doc.document_type,
        original_filename=doc.original_filename,
        extraction_status=doc.extraction_status,
        extraction_error=doc.extraction_error,
        extracted_data=doc.extracted_data,
    )


def to_claim_out(claim: Claim, documents: list[ClaimDocument]) -> ClaimOut:
    return ClaimOut(
        claim_id=claim.claim_id,
        customer_id=claim.customer_id,
        policy_number=claim.policy_number,
        claim_type=claim.claim_type,
        claim_amount=float(claim.claim_amount),
        hospital_id=claim.hospital_id,
        admission_date=claim.admission_date,
        status=claim.status,
        documents=[to_document_out(doc) for doc in documents],
    )


async def _claim_documents(
    session: AsyncSession, claim_id: str
) -> list[ClaimDocument]:
    result = await session.execute(
        select(ClaimDocument)
        .where(ClaimDocument.claim_id == claim_id)
        .order_by(ClaimDocument.id)
    )
    return list(result.scalars())


@app.post("/claims", status_code=status.HTTP_201_CREATED, response_model=ClaimOut)
async def create_claim(body: ClaimIn, session: SessionDep) -> ClaimOut:
    if await session.get(Claim, body.claim_id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Claim already exists.")

    if await session.get(Policy, body.policy_number) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown policy {body.policy_number}.",
        )

    claim = Claim(**body.model_dump())
    session.add(claim)
    await session.commit()
    await session.refresh(claim)

    return to_claim_out(claim, [])


@app.get("/claims/{claim_id}", response_model=ClaimOut)
async def get_claim(claim_id: str, session: SessionDep) -> ClaimOut:
    claim = await session.get(Claim, claim_id)
    if claim is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found.")

    documents = await _claim_documents(session, claim_id)
    return to_claim_out(claim, documents)


@app.post(
    "/claims/{claim_id}/documents",
    status_code=status.HTTP_201_CREATED,
    response_model=DocumentOut,
)
async def upload_document(
    claim_id: str,
    document_type: Annotated[str, Form()],
    file: Annotated[UploadFile, File()],
    session: SessionDep,
) -> DocumentOut:
    """Store a PDF, read its text and extract its structured fields.

    The response status says what happened: "extracted", "needs_ocr" or
    "extraction_failed". Only "extracted" documents count toward the claim.
    """
    if document_type not in DOCUMENT_FIELDS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Unknown document_type. Use one of: {', '.join(DOCUMENT_FIELDS)}.",
        )

    if await session.get(Claim, claim_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found.")

    content = await file.read(MAX_PDF_BYTES + 1)
    if len(content) > MAX_PDF_BYTES:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            "PDF must be 10 MB or smaller.",
        )
    if not content.startswith(PDF_SIGNATURE):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "File is not a PDF."
        )

    try:
        text = extract_pdf_text(content)
    except PdfReadError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Could not read PDF: {exc}",
        ) from exc

    storage_key = f"claims/{claim_id}/{document_type}/{uuid4().hex}.pdf"
    try:
        await put_pdf(storage_key, content)
    except StorageError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    outcome = await run_extraction(document_type, text)

    result = await session.execute(
        select(ClaimDocument).where(
            ClaimDocument.claim_id == claim_id,
            ClaimDocument.document_type == document_type,
        )
    )
    doc = result.scalar_one_or_none() or ClaimDocument(
        claim_id=claim_id,
        document_type=document_type,
        original_filename="",
        storage_path="",
    )
    previous_key = doc.storage_path if doc.id is not None else None

    doc.original_filename = file.filename or f"{document_type}.pdf"
    doc.storage_path = storage_key
    doc.extracted_text = text
    doc.extracted_data = outcome.data
    doc.extraction_status = outcome.status
    doc.extraction_error = outcome.error

    session.add(doc)
    await session.commit()
    await session.refresh(doc)

    # Re-uploading replaces the old file. Remove it once the new one is saved.
    if previous_key and previous_key != storage_key:
        try:
            await delete_pdf(previous_key)
        except StorageError:
            pass  # The database row already points at the new file.

    return to_document_out(doc)


@app.post("/claims/{claim_id}/assessment", response_model=AssessmentOut)
async def create_assessment(claim_id: str) -> AssessmentOut:
    try:
        run = await assess_claim(claim_id)
    except ClaimNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Claim not found.") from exc

    return AssessmentOut(
        assessment=run.assessment,
        requests=run.requests,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        fallback_from=run.fallback_from,
    )
