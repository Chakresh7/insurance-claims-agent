
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Column, DateTime, Numeric
from sqlmodel import Field, Relationship, SQLModel


class Policy(SQLModel, table=True):
    __tablename__ = "policies"

    policy_number: str = Field(primary_key=True)
    status: str

    coverage_limit: Decimal = Field(
        sa_column=Column(Numeric(12, 2), nullable=False)
    )

    deductible: Decimal = Field(
        sa_column=Column(Numeric(12, 2), nullable=False)
    )

    used_amount: Decimal = Field(
        default=Decimal(0),
        sa_column=Column(
            Numeric(12, 2),
            nullable=False,
            default=Decimal(0)
        )
    )

    covered_types: list = Field(sa_column=Column(JSON))
    exclusions: list = Field(sa_column=Column(JSON))

    claims: list["Claim"] = Relationship(back_populates="policy")


class Claim(SQLModel, table=True):
    __tablename__ = "claims"

    claim_id: str = Field(primary_key=True)
    customer_id: str = Field(index=True)

    policy_number: str = Field(
        foreign_key="policies.policy_number"
    )

    claim_type: str
    claim_amount: Decimal = Field(
        sa_column=Column(Numeric(12, 2), nullable=False)
    )

    hospital_id: str | None = Field(default=None, index=True)
    admission_date: date | None = None

    status: str = Field(default="submitted")

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True)
    )

    policy: Policy = Relationship(back_populates="claims")
    documents: list["ClaimDocument"] = Relationship(
        back_populates="claim"
    )


class ClaimDocument(SQLModel, table=True):
    __tablename__ = "claim_documents"

    id: int | None = Field(default=None, primary_key=True)

    claim_id: str = Field(
        foreign_key="claims.claim_id"
    )

    document_type: str
    original_filename: str
    storage_path: str

    extracted_text: str | None = None
    extracted_data: dict | None = Field(
        default=None,
        sa_column=Column(JSON, nullable=True)
    )

    # "extracted": structured fields are available for the agents.
    # "needs_ocr": the PDF has no text layer, so nothing could be read.
    # "extraction_failed": the model could not produce valid fields.
    extraction_status: str = Field(default="pending")
    extraction_error: str | None = None

    claim: Claim = Relationship(back_populates="documents")


class ClaimEvent(SQLModel, table=True):
    __tablename__ = "claim_events"

    id: int | None = Field(default=None, primary_key=True)

    claim_id: str = Field(
        foreign_key="claims.claim_id"
    )

    agent_name: str
    event_type: str

    details: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON, nullable=False)
    )

    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_type=DateTime(timezone=True)
    )
