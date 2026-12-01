from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from schemas.claim import ClaimAssessment


class HospitalBillFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_start_date: date
    amount: Decimal = Field(gt=0)


class DischargeSummaryFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    admission_date: date


class PrescriptionFields(BaseModel):
    model_config = ConfigDict(extra="forbid")


# Each document type the agents rely on, and the fields it must provide.
DOCUMENT_FIELDS: dict[str, type[BaseModel]] = {
    "hospital_bill": HospitalBillFields,
    "discharge_summary": DischargeSummaryFields,
    "medical_prescription": PrescriptionFields,
}


class ClaimIn(BaseModel):
    claim_id: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    policy_number: str = Field(min_length=1, max_length=64)
    claim_type: str = Field(min_length=1, max_length=64)
    claim_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    hospital_id: str | None = Field(default=None, max_length=64)
    admission_date: date | None = None


class DocumentOut(BaseModel):
    document_type: str
    original_filename: str
    extraction_status: str
    extraction_error: str | None
    extracted_data: dict | None


class ClaimOut(BaseModel):
    claim_id: str
    customer_id: str
    policy_number: str
    claim_type: str
    claim_amount: float
    hospital_id: str | None
    admission_date: date | None
    status: str
    documents: list[DocumentOut]


class AssessmentOut(BaseModel):
    assessment: ClaimAssessment
    requests: int
    input_tokens: int
    output_tokens: int
    fallback_from: str | None
