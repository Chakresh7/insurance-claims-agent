"""Turn an uploaded PDF into the structured fields the agents use.

Pipeline for one document:
1. pypdf reads the text layer.
2. A small agent per document type converts that text into the typed
   fields defined in schemas/api.py. The output is validated by Pydantic.
3. The caller stores the result with a status describing the outcome.
"""

from dataclasses import dataclass
from io import BytesIO

from agents import Agent, AgentsException, Runner
from openai import OpenAIError
from pydantic import BaseModel, ValidationError
from pypdf import PdfReader

from schemas.api import (
    DischargeSummaryFields,
    HospitalBillFields,
    PrescriptionFields,
)

EXTRACTION_MODEL = "gpt-4.1-mini"
MAX_TEXT_CHARS = 20_000

_EXTRACTORS: dict[str, Agent] = {
    "hospital_bill": Agent(
        name="Hospital Bill Extractor",
        model=EXTRACTION_MODEL,
        instructions=(
            "Read the hospital bill text and extract two values: "
            "service_start_date (the first date of service, ISO yyyy-mm-dd) "
            "and amount (the total billed, as a number). "
            "Use only what the text states. Never guess a value."
        ),
        output_type=HospitalBillFields,
    ),
    "discharge_summary": Agent(
        name="Discharge Summary Extractor",
        model=EXTRACTION_MODEL,
        instructions=(
            "Read the discharge summary text and extract admission_date "
            "(the date of admission, ISO yyyy-mm-dd). "
            "Use only what the text states. Never guess a value."
        ),
        output_type=DischargeSummaryFields,
    ),
}

# Documents that only need to be present, with no values to read.
_NO_FIELDS = {"medical_prescription": PrescriptionFields}


@dataclass(frozen=True)
class ExtractionResult:
    status: str
    data: dict | None
    error: str | None


def extract_pdf_text(content: bytes) -> str:
    """Return the text layer of a PDF. Empty if the PDF has no text."""
    reader = PdfReader(BytesIO(content))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


async def _extract_fields(document_type: str, text: str) -> BaseModel:
    result = await Runner.run(
        starting_agent=_EXTRACTORS[document_type],
        input=text[:MAX_TEXT_CHARS],
        max_turns=3,
    )
    return result.final_output


async def run_extraction(document_type: str, text: str) -> ExtractionResult:
    if not text.strip():
        return ExtractionResult(
            status="needs_ocr",
            data=None,
            error="The PDF has no text layer. Scanned documents need OCR.",
        )

    if document_type in _NO_FIELDS:
        return ExtractionResult(
            status="extracted",
            data=_NO_FIELDS[document_type]().model_dump(mode="json"),
            error=None,
        )

    try:
        fields = await _extract_fields(document_type, text)
    except (AgentsException, OpenAIError, ValidationError) as exc:
        # The model call or its output validation failed. Keep the upload
        # and record why, so a reviewer can see the document was not read.
        return ExtractionResult(
            status="extraction_failed",
            data=None,
            error=f"Could not extract fields: {exc}",
        )

    return ExtractionResult(
        status="extracted",
        data=fields.model_dump(mode="json"),
        error=None,
    )
